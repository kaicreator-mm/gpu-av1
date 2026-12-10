#pragma once
#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <vector>
namespace hetero {
// Exact-size classes avoid fragmentation-induced denial for a sealed set of
// concurrent slot shapes. Allocation callbacks require the caller's context.
enum class PoolSpace : unsigned {device,pinned};
struct PoolLease {
    std::size_t slot{};
    uint64_t ticket{},owner{},bytes{},handle{};
    PoolSpace space{};
    bool reused{};
    explicit operator bool()const noexcept{return ticket!=0;}
};
struct BackingPoolStats {
    uint64_t device_bytes{},pinned_bytes{},peak_device{},peak_pinned{};
    uint64_t allocations{},frees{},borrows{},reuses{},cross_owner_reuses{},returns{},quarantined{},live{};
    bool closed{},failed{};
};
class BoundedBackingPool {
    enum class State {idle,live,quarantined,freed};
    struct Block {PoolSpace space;uint64_t bytes,handle,ticket,owner;State state;};
    uint64_t device_cap_,pinned_cap_,next_=1;
    std::size_t max_blocks_;
    std::function<uint64_t(PoolSpace,uint64_t)> allocate_;
    std::function<bool(PoolSpace,uint64_t)> release_;
    mutable std::mutex mutex_;
    std::vector<Block> blocks_;
    BackingPoolStats stats_;
    static void need(bool ok,const char* s){if(!ok)throw std::runtime_error(s);}
    uint64_t& bytes(PoolSpace s){return s==PoolSpace::device?stats_.device_bytes:stats_.pinned_bytes;}
public:
    BoundedBackingPool(uint64_t device,uint64_t pinned,std::size_t max_blocks,
        std::function<uint64_t(PoolSpace,uint64_t)> allocate,
        std::function<bool(PoolSpace,uint64_t)> release)
        :device_cap_(device),pinned_cap_(pinned),max_blocks_(max_blocks),allocate_(std::move(allocate)),release_(std::move(release)){
        need(device&&pinned&&max_blocks&&allocate_&&release_,"pool admission");blocks_.reserve(max_blocks);
    }
    BoundedBackingPool(const BoundedBackingPool&)=delete;
    BoundedBackingPool& operator=(const BoundedBackingPool&)=delete;
    // Explicit close is required; destructor cannot establish GPU quiescence.
    PoolLease borrow(PoolSpace space,uint64_t extent,uint64_t owner){
        std::lock_guard lock(mutex_);
        need(!stats_.closed&&!stats_.failed&&extent&&owner&&next_!=std::numeric_limits<uint64_t>::max(),"pool borrow scope");
        need(space==PoolSpace::device||space==PoolSpace::pinned,"pool space");
        for(std::size_t i=0;i<blocks_.size();++i){auto& b=blocks_[i];
            if(b.state!=State::idle||b.space!=space||b.bytes!=extent)continue;
            ++stats_.reuses;stats_.cross_owner_reuses+=b.owner!=owner;
            b.owner=owner;b.ticket=next_++;b.state=State::live;
            ++stats_.borrows;++stats_.live;return {i,b.ticket,owner,extent,b.handle,space,true};
        }
        auto& used=bytes(space);const auto cap=space==PoolSpace::device?device_cap_:pinned_cap_;
        need(blocks_.size()<max_blocks_&&used<=cap&&extent<=cap-used,"pool exhausted");
        const auto handle=allocate_(space,extent);need(handle!=0,"pool allocation");
        blocks_.push_back({space,extent,handle,next_++,owner,State::live});
        used+=extent;auto& peak=space==PoolSpace::device?stats_.peak_device:stats_.peak_pinned;
        if(used>peak)peak=used;
        ++stats_.allocations;++stats_.borrows;++stats_.live;
        return {blocks_.size()-1,blocks_.back().ticket,owner,extent,handle,space,false};
    }
    // The provider, not this allocator, establishes completion proof.
    bool give_back(const PoolLease& l,uint64_t owner,bool quiescent){
        std::lock_guard lock(mutex_);
        if(stats_.closed||!l||l.slot>=blocks_.size()||owner!=l.owner)return false;
        auto& b=blocks_[l.slot];
        if(b.state!=State::live||b.ticket!=l.ticket||b.owner!=owner||b.bytes!=l.bytes||b.handle!=l.handle||b.space!=l.space)return false;
        --stats_.live;++stats_.returns;
        b.state=quiescent?State::idle:State::quarantined;
        if(!quiescent){++stats_.quarantined;stats_.failed=true;}
        return true;
    }
    BackingPoolStats stats()const{std::lock_guard lock(mutex_);return stats_;}
    // All workers joined, context current and independently synchronized.
    // A quarantined block may be freed only with this stronger proof, but
    // the receipt still records the earlier failure and refuses new work.
    bool close(bool context_quiescent){
        std::lock_guard lock(mutex_);
        if(stats_.closed)return stats_.device_bytes==0&&stats_.pinned_bytes==0;
        if(!context_quiescent||stats_.live)return false;
        stats_.closed=true;bool ok=true;
        for(auto& b:blocks_){bool freed=false;
            try{freed=release_(b.space,b.handle);}catch(...){freed=false;}
            if(freed){b.state=State::freed;bytes(b.space)-=b.bytes;++stats_.frees;}
            else{ok=false;stats_.failed=true;}
        }
        return ok;
    }
};
}

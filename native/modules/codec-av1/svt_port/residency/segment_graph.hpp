#pragma once
// SVT owns picture/reference decisions and task readiness. R8 owns admission,
// completion proofs and retirement. A fragment is a bounded, already-ready
// segment/SB subgraph; this class never infers readiness from queue depth.
#include "hetero/rolling_lifetime.hpp"
#include <set>
#include <stdexcept>
#include <utility>
namespace r9svt {
struct FrameBinding {
    hetero::Id session,object,epoch,storage,slot;
    uint64_t bytes;
    hetero::ReplicaSlot replica()const{return {{{session,object,epoch},storage},slot,bytes};}
};
class SegmentGraph {
    hetero::RollingLifetimeCompiler lifetime_;
    std::vector<hetero::MixedWork> work_;
    std::set<hetero::Id> tasks_;
    hetero::Id session_,last_{};
    size_t limit_;
    bool consumed_{}, poisoned_{};
    static void require(bool b,const char*m){if(!b)throw std::logic_error(m);}
    void binding(const FrameBinding& b)const{require(!consumed_&&!poisoned_&&b.session==session_&&b.object&&b.epoch&&b.storage&&b.slot&&b.bytes,"frame identity");}
    void append(hetero::MixedWork w){
        require(!consumed_&&!poisoned_&&w.id>last_&&work_.size()<limit_&&w.available&&w.launch&&
                w.work.valid()&&w.kept.valid()&&w.release.valid(),"segment work");
        last_=w.id;tasks_.insert(w.id);work_.push_back(std::move(w));
    }
public:
    SegmentGraph(hetero::Id session,size_t slots,size_t readers,size_t limit):
      lifetime_(slots,readers),session_(session),limit_(limit){
        require(session&&limit&&limit<=256,"segment limits");
    }
    // Only already-published provider backing. The provider keeps the
    // real native reference hold; a FrameBinding is not itself a lease.
    void initial(FrameBinding b){try{binding(b);lifetime_.initial(b.replica());}catch(...){poisoned_=true;throw;}}
    // Producer writes a whole reserved slot. Reuse waits for all old
    // readers and final completion. No allocation or transfer is implied.
    void publish(FrameBinding b,hetero::MixedWork w){
        try{binding(b);append(std::move(w));lifetime_.publish(b.replica(),last_,hetero::MixedPhase::finished);}catch(...){poisoned_=true;throw;}
    }
    void compute(std::span<const FrameBinding> inputs,hetero::MixedWork w){
        try{require(!inputs.empty(),"missing input");for(auto b:inputs)binding(b);
        append(std::move(w));for(auto b:inputs)lifetime_.read(b.replica().replica,last_,hetero::MixedPhase::finished);}catch(...){poisoned_=true;throw;}
    }
    // Native owner supplies stage dependency only after original
    // HME/prune/reference/TXB context semantics are known.
    void after(hetero::Id predecessor,hetero::Id successor){
        try{require(!consumed_&&!poisoned_&&tasks_.contains(predecessor)&&tasks_.contains(successor),"unknown semantic task");
        lifetime_.dependency(predecessor,successor,hetero::MixedPhase::finished);}catch(...){poisoned_=true;throw;}
    }
    hetero::MixedStats run(hetero::Credits caps,bool serialized=false){
        require(!consumed_&&!poisoned_&&!work_.empty(),"single-use fragment");consumed_=true;
        auto edges=lifetime_.take_edges();
        hetero::MixedQueueOptions options{};options.enabled=true;options.edges=edges;
        return hetero::execute_mixed_frontier(caps,work_,serialized,options);
    }
};
}

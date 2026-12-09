#pragma once
#include "frame_layout.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <algorithm>
#include <cstring>
#include <memory>
#include <span>
#include <thread>
#include <vector>

namespace gav1::r5 {
// Fixed physical storage, no scheduling or logical ownership ledger.
// Caller owns neutral admission, publication, acquisition, release, commit.
// A shared VersionLifetime binds a physical slot until neutral retirement.
enum class FrameKind { original, filtered };
struct FrameDmaStats {uint64_t device_bytes{},pinned_bytes{},h2d{},d2h{},uploads{},downloads{},recycles{};bool terminal{},destroyed{},quarantined{};};
class FrameDmaPool {
    using V=void*;using D=uint64_t;
    struct Slot {D ptr{};FrameKind kind{};std::shared_ptr<hetero::VersionLifetime> life;};
    struct Lane {V pin{},stream{},event{};bool busy{};Slot* slot{};};
    struct State {
        hetero::CudaDriver a;V ctx{};FrameStorage f;
        std::vector<Slot> slots;std::vector<Lane> lanes;
        FrameDmaStats stats;const std::thread::id owner=std::this_thread::get_id();
        static void need(bool x,const char* msg){if(!x)throw std::logic_error(msg);}
        static void check(int rc,const char* msg){if(rc)throw std::runtime_error(std::string(msg)+":"+std::to_string(rc));}
        void usable()const{need(owner==std::this_thread::get_id()&&!stats.terminal,"frame DMA owner terminal");}
        bool close()noexcept{
            if(stats.terminal)return stats.destroyed&&!stats.quarantined;
            if(owner!=std::this_thread::get_id())return false;
            stats.terminal=true;
            if(!ctx){stats.destroyed=true;return true;}
            bool safe=a.ctx_sync()==0;
            if(safe){
                auto ok=[&](int rc){if(rc)safe=false;};
                for(auto& l:lanes){if(l.event)ok(a.event_destroy(l.event));if(l.stream)ok(a.stream_destroy(l.stream));if(l.pin)ok(a.unpin(l.pin));}
                for(auto& s:slots)if(s.ptr)ok(a.free(s.ptr));
            }
            stats.destroyed=a.ctx_destroy(ctx)==0;ctx=nullptr;
            stats.quarantined=!safe||!stats.destroyed;
            // On uncertain DMA no individual reuse or publication.
            return !stats.quarantined;
        }
        bool abort()noexcept{for(auto& s:slots)if(s.life)s.life->quarantine();return close();}
        ~State(){abort();}
        Slot& find(const std::shared_ptr<hetero::VersionLifetime>& v,FrameKind k){
            usable();need(bool(v),"null version");
            for(auto& s:slots)if(s.life==v&&s.kind==k)return s;
            throw std::logic_error("frame version not resident in requested kind");
        }
        Lane& lane(){usable();for(auto& l:lanes)if(!l.busy)return l;throw std::length_error("frame DMA backpressure");}
        bool ready(Lane& l){
            usable();int rc=a.query(l.event);if(rc==600)return false;check(rc,"frame DMA event");return true;
        }
        void pack(void* dst,std::span<const uint8_t> src){
            auto* d=static_cast<uint8_t*>(dst);std::memset(d,0,f.bytes);size_t at=0;
            for(auto p:f.planes)for(uint64_t y=0;y<p.rows;++y){std::memcpy(d+p.offset+y*p.pitch,src.data()+at,p.width);at+=p.width;}
        }
        void unpack(std::span<uint8_t> dst,const void* src){
            auto* d=static_cast<const uint8_t*>(src);size_t at=0;
            for(auto p:f.planes)for(uint64_t y=0;y<p.rows;++y){std::memcpy(dst.data()+at,d+p.offset+y*p.pitch,p.width);at+=p.width;}
        }
    };
    std::shared_ptr<State> s_;
public:
    // Padded contiguous staging: one DMA per frame rather than per row.
    // Charge actual padded pinned bytes, not the packed-staging estimate.
    FrameDmaPool(const hetero::ResourceProfile& p,uint32_t w,uint32_t h,unsigned originals,unsigned filtered,unsigned lanes){
        using hetero::Resource;
        auto f=frame_storage420(w,h);
        auto charge=frame_pool_charge(f,originals,filtered,lanes,0,p.admitted[Resource::device_bytes],p.admitted[Resource::pinned_bytes],p.admitted[Resource::scratch_bytes]);
        const auto pin=checked_mul(f.bytes,lanes);
        State::need(p.snapshot&&p.gpu_admitted&&p.admitted.valid()&&pin<=p.admitted[Resource::pinned_bytes]&&lanes<=p.admitted[Resource::task_slots]&&lanes<=p.admitted[Resource::event_slots],"frame DMA admission");
        auto s=std::make_shared<State>();s->f=f;s->slots.resize(originals+filtered);s->lanes.resize(lanes);
        State::check(s->a.init(0),"init");int d,major,minor;
        State::check(s->a.dev(&d,0),"device");State::check(s->a.attr(&major,75,d),"SM major");State::check(s->a.attr(&minor,76,d),"SM minor");
        State::need(major==7&&minor==0,"SM70 required");
        State::check(s->a.ctx_create(&s->ctx,0,d),"context");
        for(unsigned i=0;i<s->slots.size();++i){auto& x=s->slots[i];x.kind=i<originals?FrameKind::original:FrameKind::filtered;State::check(s->a.alloc(&x.ptr,f.bytes),"frame allocation");}
        for(auto& l:s->lanes){State::check(s->a.pin(&l.pin,f.bytes,0),"frame pinned");State::check(s->a.stream_create(&l.stream,1),"frame stream");State::check(s->a.event_create(&l.event,2),"frame event");}
        s->stats.device_bytes=charge.device_bytes;s->stats.pinned_bytes=pin;s_=std::move(s);
    }
    FrameDmaPool(const FrameDmaPool&)=delete;
    FrameDmaPool& operator=(const FrameDmaPool&)=delete;
    ~FrameDmaPool(){if(s_&&!s_->stats.terminal)s_->abort();}
    FrameStorage layout()const{return s_->f;}
    FrameDmaStats stats()const{return s_->stats;}
    std::unique_ptr<hetero::CompletionEvent> upload(const hetero::Operation& op,const std::shared_ptr<hetero::VersionLifetime>& v,FrameKind k,std::span<const uint8_t> input){
        auto s=s_;s->usable();State::need(v&&!v->available()&&input.size()==s->f.active_bytes,"upload extent/version");
        Slot* slot=nullptr;
        for(auto& x:s->slots){State::need(!x.life||x.life->id()!=v->id(),"duplicate resident identity");if(!slot&&!x.life&&x.kind==k)slot=&x;}
        if(!slot)throw std::length_error("frame slot backpressure");
        auto* l=&s->lane();
        // Binding event may reject an unadmitted operation before launch.
        return std::make_unique<hetero::CudaCompletion>(op,[s,slot,l,v,input]{
            slot->life=v;l->busy=true;l->slot=slot;s->pack(l->pin,input);
            State::check(s->a.h2d(slot->ptr,l->pin,s->f.bytes,l->stream),"frame H2D");
            State::check(s->a.record(l->event,l->stream),"frame H2D event");
        },[s,l]{if(!s->ready(*l))return false;l->busy=false;l->slot=nullptr;s->stats.h2d+=s->f.bytes;++s->stats.uploads;return true;},[s]{return s->abort();});
    }
    // Diagnostic readback. Caller must acquire the reader in the existing
    // neutral lifetime before invoking and retain destination until proof.
    std::unique_ptr<hetero::CompletionEvent> download(const hetero::Operation& op,const std::shared_ptr<hetero::VersionLifetime>& v,FrameKind k,std::span<uint8_t> output){
        auto s=s_;auto* slot=&s->find(v,k);State::need(v->available()&&output.size()==s->f.active_bytes,"download extent/version");
        auto* l=&s->lane();
        return std::make_unique<hetero::CudaCompletion>(op,[s,slot,l]{
            l->busy=true;l->slot=slot;State::check(s->a.d2h(l->pin,slot->ptr,s->f.bytes,l->stream),"frame D2H");
            State::check(s->a.record(l->event,l->stream),"frame D2H event");
        },[s,l,output]{if(!s->ready(*l))return false;s->unpack(output,l->pin);l->busy=false;l->slot=nullptr;s->stats.d2h+=s->f.bytes;++s->stats.downloads;return true;},[s]{return s->abort();});
    }
    void retire(const std::shared_ptr<hetero::VersionLifetime>& v,FrameKind k){
        auto& x=s_->find(v,k);
        // No physical recycle unless neutral producer/readers/commit/seal
        // certify retirement. The physical binding is not independent authority.
        for(const auto& l:s_->lanes)State::need(!l.busy||l.slot!=&x,"physical DMA still active");
        v->retire();x.life.reset();++s_->stats.recycles;
    }
    bool close(){
        s_->usable();for(auto& x:s_->slots)State::need(!x.life,"unretired frame");
        for(auto& l:s_->lanes)State::need(!l.busy,"active DMA");
        return s_->close();
    }
    bool abort()noexcept{return s_->abort();}
};
}

#pragma once
#include "frame_layout.hpp"
#include "resident_frame.hpp"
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
struct FrameDmaStats {uint64_t device_bytes{},pinned_bytes{},h2d{},d2h{},uploads{},downloads{},recycles{},device_ops{},device_read_bytes{},device_write_bytes{};bool terminal{},destroyed{},quarantined{};uint64_t region_downloads{},region_d2h{},region_active_bytes{};};
class FrameDmaPool {
    using V=void*;using D=uint64_t;
    struct Slot {D ptr{};FrameKind kind{};std::shared_ptr<ResidentFrame> life;};
    struct Lane {V pin{},stream{},event{};bool busy{};Slot* slot{};Slot* read0{};Slot* read1{};};
    struct State {
        hetero::CudaDriver a;V ctx{},module{},kernel{};FrameStorage f;
        int(*current)(V*){};hetero::Credits work_caps{};
        std::vector<Slot> slots;std::vector<Lane> lanes;
        FrameDmaStats stats;const std::thread::id owner=std::this_thread::get_id();
        static void need(bool x,const char* msg){if(!x)throw std::logic_error(msg);}
        static void check(int rc,const char* msg){if(rc)throw std::runtime_error(std::string(msg)+":"+std::to_string(rc));}
        void usable()const{need(owner==std::this_thread::get_id()&&!stats.terminal,"frame DMA owner terminal");V c{};check(current(&c),"current context");need(c==ctx,"wrong frame context");}
        bool close()noexcept{
            if(owner!=std::this_thread::get_id())return false;
            if(stats.terminal)return stats.destroyed&&!stats.quarantined;
            stats.terminal=true;
            if(!ctx){stats.destroyed=true;return true;}
            V c{};bool safe=current&&current(&c)==0&&c==ctx&&a.ctx_sync()==0;
            if(safe){
                auto ok=[&](int rc){if(rc)safe=false;};
                for(auto& l:lanes){if(l.event)ok(a.event_destroy(l.event));if(l.stream)ok(a.stream_destroy(l.stream));if(l.pin)ok(a.unpin(l.pin));}
                for(auto& s:slots)if(s.ptr)ok(a.free(s.ptr));
                if(module)ok(a.unload(module));
            }
            stats.destroyed=a.ctx_destroy(ctx)==0;ctx=nullptr;
            stats.quarantined=!safe||!stats.destroyed;
            // On uncertain DMA no individual reuse or publication.
            return !stats.quarantined;
        }
        bool abort()noexcept{if(owner!=std::this_thread::get_id())return false;for(auto& s:slots)if(s.life)s.life->quarantine();return close();}
        ~State(){abort();}
        Slot& find(const std::shared_ptr<ResidentFrame>& v,FrameKind k){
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
        auto s=std::make_shared<State>();s->f=f;s->work_caps=p.admitted;
        // The caller admits transient work from this residual envelope,
        // never from the original full budget again.
        s->work_caps[Resource::device_bytes]-=charge.device_bytes;
        s->work_caps[Resource::pinned_bytes]-=pin;
        s->work_caps[Resource::host_bytes]-=pin;
        s->work_caps[Resource::scratch_bytes]=std::min(s->work_caps[Resource::scratch_bytes],s->work_caps[Resource::device_bytes]);
        s->work_caps[Resource::task_slots]=lanes;s->work_caps[Resource::event_slots]=lanes;
        s->a.bind(s->current,"cuCtxGetCurrent");s->slots.resize(originals+filtered);s->lanes.resize(lanes);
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
    hetero::Credits work_credits()const{s_->usable();return s_->work_caps;}
    std::unique_ptr<hetero::CompletionEvent> upload(const hetero::Operation& op,const std::shared_ptr<ResidentFrame>& v,FrameKind k,std::span<const uint8_t> input){
        auto s=s_;s->usable();State::need(v&&v->produced_by(op)&&!v->available()&&input.size()==s->f.active_bytes,"upload extent/version");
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
    // Diagnostic readback. Provider acquires the neutral reader before binding the event;
    // caller retains destination and releases reader with actual proof.
    std::unique_ptr<hetero::CompletionEvent> download(const hetero::Operation& op,const std::shared_ptr<ResidentFrame>& v,FrameKind k,std::span<uint8_t> output){
        auto s=s_;auto* slot=&s->find(v,k);State::need(v->available()&&output.size()==s->f.active_bytes,"download extent/version");
        auto* l=&s->lane();
        try{v->acquire(op);
        return std::make_unique<hetero::CudaCompletion>(op,[s,slot,l]{
            l->busy=true;l->slot=slot;State::check(s->a.d2h(l->pin,slot->ptr,s->f.bytes,l->stream),"frame D2H");
            State::check(s->a.record(l->event,l->stream),"frame D2H event");
        },[s,l,output]{if(!s->ready(*l))return false;s->unpack(output,l->pin);l->busy=false;l->slot=nullptr;s->stats.d2h+=s->f.bytes;++s->stats.downloads;return true;},[s]{return s->abort();});
        }catch(...){s->abort();throw;}
    }
    // Immutable region read using the existing admitted lane and slot.
    // One contiguous padded row-band transfer; no per-row DMA or extra pool.
    std::unique_ptr<hetero::CompletionEvent> download_region(
            const hetero::Operation& op,const std::shared_ptr<ResidentFrame>& v,FrameKind k,
            unsigned plane,uint64_t x,uint64_t y,uint64_t w,uint64_t h,std::span<uint8_t> output){
        auto s=s_;auto* slot=&s->find(v,k);auto r=region_read(s->f,plane,x,y,w,h);
        State::need(v->available()&&output.size()==r.active_bytes,"region extent/version");
        auto* l=&s->lane();
        try{v->acquire(op);
        return std::make_unique<hetero::CudaCompletion>(op,[s,slot,l,r]{
            l->busy=true;l->slot=slot;
            State::check(s->a.d2h(l->pin,slot->ptr+r.offset,r.transfer_bytes,l->stream),"region D2H");
            State::check(s->a.record(l->event,l->stream),"region D2H event");
        },[s,l,r,output]{
            if(!s->ready(*l))return false;
            unpack_region(r,{static_cast<const uint8_t*>(l->pin),size_t(r.transfer_bytes)},output);
            l->busy=false;l->slot=nullptr;s->stats.d2h+=r.transfer_bytes;
            ++s->stats.region_downloads;s->stats.region_d2h+=r.transfer_bytes;s->stats.region_active_bytes+=r.active_bytes;
            return true;
        },[s]{return s->abort();});
        }catch(...){s->abort();throw;}
    }
    // Diagnostic native kernel in the SAME context and storage as DMA.
    // Not AV1 prediction, filter or normative reconstruction. Deliberately
    // limited to this sealed operation; no raw device address escapes.
    // Caller owns the producer; provider binds both neutral reader acquisitions before event creation.
    std::unique_ptr<hetero::CompletionEvent> blend_witness(
            const hetero::Operation& op,const std::shared_ptr<ResidentFrame>& original,
            const std::shared_ptr<ResidentFrame>& prior,
            const std::shared_ptr<ResidentFrame>& output){
        auto s=s_;auto* a=&s->find(original,FrameKind::original);auto* b=&s->find(prior,FrameKind::filtered);
        State::need(original->available()&&prior->available()&&output&&output->produced_by(op)&&!output->available(),"device dependency");
        auto x=original->id(),y=prior->id(),z=output->id();
        State::need(x.session==y.session&&x.session==z.session&&x.version==z.version&&y.version<z.version,"device generation");
        Slot* dst=nullptr;
        for(auto& q:s->slots){State::need(!q.life||q.life->id()!=z,"duplicate device output");if(!dst&&!q.life&&q.kind==FrameKind::filtered)dst=&q;}
        if(!dst)throw std::length_error("filtered bank backpressure");
        auto* l=&s->lane();
        try{original->acquire(op);prior->acquire(op);
        return std::make_unique<hetero::CudaCompletion>(op,[s,a,b,dst,l,output]{
            if(!s->kernel){
                // JIT once per context. Zero local/shared memory required.
                static constexpr char ptx[]=R"ptx(
.version 6.0
.target sm_70
.address_size 64
.visible .entry blend(.param .u64 src,.param .u64 ref,.param .u64 dst,.param .u32 n) {
.reg .pred %p;
.reg .b32 %r<10>;
.reg .b64 %d<8>;
ld.param.u64 %d0,[src];
ld.param.u64 %d1,[ref];
ld.param.u64 %d2,[dst];
ld.param.u32 %r0,[n];
mov.u32 %r1,%ctaid.x;
mov.u32 %r2,%ntid.x;
mov.u32 %r3,%tid.x;
mad.lo.u32 %r4,%r1,%r2,%r3;
setp.ge.u32 %p,%r4,%r0;
@%p bra DONE;
cvt.u64.u32 %d3,%r4;
add.u64 %d4,%d0,%d3;
add.u64 %d5,%d1,%d3;
add.u64 %d6,%d2,%d3;
ld.global.u8 %r5,[%d4];
ld.global.u8 %r6,[%d5];
add.u32 %r7,%r5,%r6;
add.u32 %r8,%r7,1;
shr.u32 %r9,%r8,1;
st.global.u8 [%d6],%r9;
DONE: ret;
}
)ptx";
                State::check(s->a.load(&s->module,ptx),"frame kernel module");
                State::check(s->a.function(&s->kernel,s->module,"blend"),"frame kernel symbol");
                int local=0,shared=0;
                State::check(s->a.fn_attr(&local,3,s->kernel),"frame kernel local");
                State::check(s->a.fn_attr(&shared,1,s->kernel),"frame kernel shared");
                State::need(local==0&&shared==0,"unexpected frame kernel scratch");
            }
            dst->life=output;l->busy=true;l->slot=dst;l->read0=a;l->read1=b;
            auto n=uint32_t(s->f.bytes);void* args[]{&a->ptr,&b->ptr,&dst->ptr,&n};
            State::check(s->a.launch(s->kernel,(n+255)/256,1,1,256,1,1,0,l->stream,args,nullptr),"frame kernel launch");
            State::check(s->a.record(l->event,l->stream),"frame kernel event");
        },[s,l]{if(!s->ready(*l))return false;l->busy=false;l->slot=l->read0=l->read1=nullptr;
            ++s->stats.device_ops;s->stats.device_read_bytes+=2*s->f.bytes;s->stats.device_write_bytes+=s->f.bytes;return true;},[s]{return s->abort();});
        }catch(...){s->abort();throw;}
    }
    void retire(const std::shared_ptr<ResidentFrame>& v,FrameKind k){
        auto& x=s_->find(v,k);
        // No physical recycle unless neutral producer/readers/commit/seal
        // certify retirement. The physical binding is not independent authority.
        for(const auto& l:s_->lanes)State::need(!l.busy||(l.slot!=&x&&l.read0!=&x&&l.read1!=&x),"physical operation still active");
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

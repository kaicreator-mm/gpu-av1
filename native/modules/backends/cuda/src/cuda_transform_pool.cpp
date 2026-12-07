#include "hetero/cuda_transform_pool.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <algorithm>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <thread>
#include <set>
namespace hetero {
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
void check(int r,const char* m){if(r)throw std::runtime_error(std::string(m)+":"+std::to_string(r));}
// Neutral deterministic integer transform. PTX JIT is done once at
// context setup, not in the measured rolling loop.
constexpr char ptx[]=R"ptx(
.version 6.0
.target sm_70
.address_size 64
.visible .entry transform(.param .u64 buf,.param .u32 n) {
.reg .pred %p;
.reg .b32 %r<10>;
.reg .b64 %d<4>;
ld.param.u64 %d0,[buf];
ld.param.u32 %r0,[n];
mov.u32 %r1,%ctaid.x;
mov.u32 %r2,%ntid.x;
mov.u32 %r3,%tid.x;
mad.lo.u32 %r4,%r1,%r2,%r3;
setp.ge.u32 %p,%r4,%r0;
@%p bra DONE;
mul.wide.u32 %d1,%r4,4;
add.u64 %d2,%d0,%d1;
ld.global.u32 %r5,[%d2];
mov.u32 %r8,32;
LOOP:
mul.lo.u32 %r6,%r5,1664525;
add.u32 %r7,%r6,1013904223;
shr.u32 %r9,%r7,13;
xor.b32 %r5,%r7,%r9;
sub.u32 %r8,%r8,1;
setp.ne.u32 %p,%r8,0;
@%p bra LOOP;
st.global.u32 [%d2],%r5;
DONE: ret;
}
)ptx";
}
struct CudaTransformPool::Impl{
    struct Slot {void* host{},*stream{},*begin{},*upload{},*computed{},*download{};uint64_t device{};DataVersion id{};bool live{},published{},releasing{},used{};};
    CudaDriver a;void* ctx{},*module{},*kernel{};std::vector<Slot> slots;
    std::set<DataVersion> seen;
    size_t n{},bytes{};TransformPoolStats stats;bool stopped{},safe{};
    std::thread::id owner=std::this_thread::get_id();
    void owned()const{need(owner==std::this_thread::get_id(),"pool owner");}
    bool close()noexcept{
        if(owner!=std::this_thread::get_id())return false;
        if(stopped)return safe;
        stopped=true;
        if(!ctx){safe=true;return true;}
        bool ok=a.ctx_sync()==0;
        if(ok){
            auto accept=[&](int rc){ok=ok&&rc==0;};
            for(auto& s:slots){
                for(auto e:{s.begin,s.upload,s.computed,s.download})if(e)accept(a.event_destroy(e));
                if(s.stream)accept(a.stream_destroy(s.stream));
                if(s.device)accept(a.free(s.device));
                if(s.host)accept(a.unpin(s.host));
            }
            if(module)accept(a.unload(module));
        }
        auto rc=a.ctx_destroy(ctx);ctx=nullptr;safe=ok&&rc==0;stats.destroyed=safe;return safe;
    }
    ~Impl(){close();}
    bool query(void* e){owned();need(!stopped,"terminal pool");int rc=a.query(e);if(rc==600)return false;check(rc,"event query");return true;}
    uint64_t time(void* a0,void* b){float ms=0;check(a.elapsed(&ms,a0,b),"event timing");return uint64_t(ms*1000000.0f);}
};
CudaTransformPool::CudaTransformPool(const ResourceProfile& p,size_t n,size_t max_slots){
    auto& c=p.admitted;
    need(p.snapshot&&p.gpu_admitted&&c.valid()&&n&&n<=UINT32_MAX-255&&n<=SIZE_MAX/4&&max_slots&&max_slots<=8,"explicit device admission");
    size_t bytes=n*4;
    auto count=std::min<uint64_t>({max_slots,c[Resource::device_bytes]/bytes,c[Resource::pinned_bytes]/bytes,
        c[Resource::host_bytes]/bytes,c[Resource::task_slots]/2,c[Resource::event_slots]});
    need(count,"no legal slot");
    auto x=std::make_unique<Impl>();x->n=n;x->bytes=bytes;
    check(x->a.init(0),"driver init");int dev;check(x->a.dev(&dev,0),"device");check(x->a.ctx_create(&x->ctx,0,dev),"context");
    check(x->a.load(&x->module,ptx),"module");check(x->a.function(&x->kernel,x->module,"transform"),"kernel");
    int local=0,shared=0;check(x->a.fn_attr(&local,3,x->kernel),"local bytes");check(x->a.fn_attr(&shared,1,x->kernel),"shared bytes");
    need(local==0&&shared==0,"unexpected scratch");
    x->slots.resize(count);
    for(auto& s:x->slots){
        check(x->a.alloc(&s.device,bytes),"device allocation");check(x->a.pin(&s.host,bytes,0),"pinned allocation");
        check(x->a.stream_create(&s.stream,1),"stream");
        for(auto e:{&s.begin,&s.upload,&s.computed,&s.download})check(x->a.event_create(e,0),"event");
    }
    x->stats.slots=count;x->stats.bytes_per_slot=bytes;x->stats.device_bytes=x->stats.pinned_bytes=count*bytes;impl_=std::move(x);
}
CudaTransformPool::~CudaTransformPool()=default;
bool CudaTransformPool::available()const{auto& p=*impl_;p.owned();return !p.stopped&&std::any_of(p.slots.begin(),p.slots.end(),[](auto& s){return !s.live;});}
std::unique_ptr<CompletionEvent> CudaTransformPool::produce(const Operation& op,DataVersion id,std::span<const uint32_t> in){
    auto& p=*impl_;p.owned();need(!p.stopped&&in.size()==p.n&&id.session&&id.object&&id.version,"produce descriptor");
    need(p.seen.size()<4096&&!p.seen.contains(id),"stale or duplicate generation");
    auto it=std::find_if(p.slots.begin(),p.slots.end(),[](auto& s){return !s.live;});need(it!=p.slots.end(),"physical pool full");
    auto& s=*it;
    return std::make_unique<CudaCompletion>(op,[&,id,in]{
        need(p.seen.insert(id).second,"generation identity");
        if(s.used)++p.stats.recycles;
        s.used=s.live=true;s.published=s.releasing=false;s.id=id;++p.stats.generations;
        p.stats.peak_live=std::max<uint64_t>(p.stats.peak_live,std::count_if(p.slots.begin(),p.slots.end(),[](auto& q){return q.live;}));
        std::memcpy(s.host,in.data(),p.bytes);
        check(p.a.record(s.begin,s.stream),"begin");
        check(p.a.h2d(s.device,s.host,p.bytes,s.stream),"H2D");
        check(p.a.record(s.upload,s.stream),"upload event");
        auto n=uint32_t(p.n);void* args[]{&s.device,&n};
        check(p.a.launch(p.kernel,(n+255)/256,1,1,256,1,1,0,s.stream,args,nullptr),"kernel launch");
        check(p.a.record(s.computed,s.stream),"compute event");p.stats.h2d+=p.bytes;
    },[&]{
        if(!p.query(s.computed))return false;
        s.published=true;p.stats.upload_ns+=p.time(s.begin,s.upload);p.stats.kernel_ns+=p.time(s.upload,s.computed);return true;
    },[&]{return p.close();});
}
std::unique_ptr<CompletionEvent> CudaTransformPool::consume(const Operation& op,DataVersion id,std::span<uint32_t> out){
    auto& p=*impl_;p.owned();need(!p.stopped&&out.size()==p.n,"consume descriptor");
    auto it=std::find_if(p.slots.begin(),p.slots.end(),[&](auto& s){return s.live&&s.id==id;});
    need(it!=p.slots.end()&&it->published&&!it->releasing,"stale or unpublished version");auto& s=*it;
    return std::make_unique<CudaCompletion>(op,[&]{
        s.releasing=true;check(p.a.record(s.begin,s.stream),"D2H begin");
        check(p.a.d2h(s.host,s.device,p.bytes,s.stream),"D2H");
        check(p.a.record(s.download,s.stream),"download event");p.stats.d2h+=p.bytes;
    },[&,out]{
        if(!p.query(s.download))return false;
        std::memcpy(out.data(),s.host,p.bytes);p.stats.download_ns+=p.time(s.begin,s.download);
        s.live=s.published=s.releasing=false;return true;
    },[&]{return p.close();});
}
TransformPoolStats CudaTransformPool::stats()const{impl_->owned();return impl_->stats;}
void CudaTransformPool::close(){auto& p=*impl_;p.owned();need(std::none_of(p.slots.begin(),p.slots.end(),[](auto& s){return s.live;}),"live physical leases");need(p.close(),"pool close");}
bool CudaTransformPool::abort()noexcept{return impl_->close();}
}

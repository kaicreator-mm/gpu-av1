#include "gav1/cuda_provider.hpp"
#include <algorithm>
#include <array>
#include <cstring>
#include <dlfcn.h>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <thread>
namespace gav1 {
namespace {
using V=void*;using D=uint64_t;using U=unsigned;using Z=size_t;using I=int;
constexpr Z input_cap=16*64+32*(8+128+8192),output_cap=64*(12+4096);
constexpr Z cap=128*1024*1024;
void need(bool v,const char* why){if(!v)throw std::runtime_error(why);}
void check(I rc,const char* why){if(rc)throw std::runtime_error(std::string(why)+"="+std::to_string(rc));}
struct Api {
    V lib{};
    I(*init)(U){};I(*dev)(I*,I){};I(*attr)(I*,I,I){};
    I(*ctx_create)(V*,U,I){};I(*ctx_destroy)(V){};I(*ctx_sync)(){};
    I(*load)(V*,const void*){};I(*unload)(V){};I(*function)(V*,V,const char*){};I(*fn_attr)(I*,I,V){};
    I(*alloc)(D*,Z){};I(*free)(D){};I(*pin)(V*,Z,U){};I(*unpin)(V){};
    I(*stream_create)(V*,U){};I(*stream_destroy)(V){};I(*event_create)(V*,U){};I(*event_destroy)(V){};
    I(*h2d)(D,const void*,Z,V){};I(*d2h)(V,D,Z,V){};I(*memset)(D,unsigned char,Z,V){};
    I(*launch)(V,U,U,U,U,U,U,U,V,V*,V*){};I(*record)(V,V){};I(*query)(V){};
    template<class F> void bind(F& f,const char* n){f=reinterpret_cast<F>(dlsym(lib,n));need(f,n);}
    Api(){
        lib=dlopen("libcuda.so.1",RTLD_NOW|RTLD_LOCAL);need(lib,"CUDA driver absent");
        try{
#define B(a,b) bind(a,#b)
            B(init,cuInit);B(dev,cuDeviceGet);B(attr,cuDeviceGetAttribute);
            B(ctx_create,cuCtxCreate_v2);B(ctx_destroy,cuCtxDestroy_v2);B(ctx_sync,cuCtxSynchronize);
            B(load,cuModuleLoadData);B(unload,cuModuleUnload);B(function,cuModuleGetFunction);B(fn_attr,cuFuncGetAttribute);
            B(alloc,cuMemAlloc_v2);B(free,cuMemFree_v2);B(pin,cuMemHostAlloc);B(unpin,cuMemFreeHost);
            B(stream_create,cuStreamCreate);B(stream_destroy,cuStreamDestroy_v2);B(event_create,cuEventCreate);B(event_destroy,cuEventDestroy_v2);
            B(h2d,cuMemcpyHtoDAsync_v2);B(d2h,cuMemcpyDtoHAsync_v2);B(memset,cuMemsetD8Async);
            B(launch,cuLaunchKernel);B(record,cuEventRecord);B(query,cuEventQuery);
#undef B
        }catch(...){dlclose(lib);throw;}
    }
    ~Api(){dlclose(lib);}
};
void put(std::vector<uint8_t>& b,U v){for(unsigned k=0;k<4;k++)b.push_back((v>>(8*k))&255);}
U get(const uint8_t* b){return U(b[0])|U(b[1])<<8|U(b[2])<<16|U(b[3])<<24;}
struct Ticket{U n,offset;};
struct Packed{std::vector<uint8_t> input;std::vector<Ticket> tickets;Z output{};};
Packed pack(std::span<const gav1_score_group> groups){
    need(!groups.empty()&&groups.size()<=32,"group cap");U count=0;
    for(auto& g:groups){
        auto n=g.coeff[0].tx_size;
        need(g.count>=1&&g.count<=2&&g.qindex==208&&(n==16||n==32||n==64)&&g.pixels==Z(n)*n&&g.source&&g.prediction,"group shape");
        for(U j=0;j<g.count;j++){
            std::array<int32_t,1024> dense{};U t=std::min<U>(n,32);
            need(g.coeff[j].tx_size==n&&g.coeff[j].eob>=2&&gav1_coeff_unpack(&g.coeff[j],dense.data(),t*t)==GAV1_OK,"sparse coefficients");
        }
        count+=g.count;
    }
    need(count<=64,"candidate cap");
    Packed p;std::vector<uint8_t> payload;
    for(auto& g:groups){
        U n=g.coeff[0].tx_size,offset=16*count+payload.size();
        put(payload,n);put(payload,g.qindex);
        for(U j=0;j<g.count;j++)for(auto v:g.coeff[j].scan)put(payload,U(int32_t(v)));
        payload.insert(payload.end(),g.source,g.source+g.pixels);
        payload.insert(payload.end(),g.prediction,g.prediction+g.pixels);
        for(U j=0;j<g.count;j++){
            put(p.input,offset);put(p.input,j);put(p.input,g.count);put(p.input,p.output);
            p.tickets.push_back({n,U(p.output)});p.output+=12+g.pixels;
        }
    }
    p.input.insert(p.input.end(),payload.begin(),payload.end());
    need(p.input.size()<=input_cap&&p.output<=output_cap,"wire cap");return p;
}
}
struct CudaFrontier::State {
    struct Slot {D in{},out{};V hi{},ho{},stream{},event{};bool reserved{};};
    Api a;V ctx{},module{},fn{};std::array<Slot,2> slots{};
    CudaFrontierStats s{};size_t reserved{};std::thread::id owner=std::this_thread::get_id();
    void owned()const{need(owner==std::this_thread::get_id(),"CUDA owner thread");}
    State(const char* path){
        try{
            need(path&&*path,"cubin path");std::ifstream f(path,std::ios::binary|std::ios::ate);
            need(bool(f),"cubin open");auto len=f.tellg();need(len>0&&len<=32*1024*1024,"cubin bound");
            std::vector<char> cubin(size_t(len),0);f.seekg(0);f.read(cubin.data(),len);need(bool(f),"cubin read");
            check(a.init(0),"cuInit");I dev=0,major=0,minor=0,threads=0,warp=0;
            check(a.dev(&dev,0),"cuDeviceGet");check(a.attr(&major,75,dev),"SM major");check(a.attr(&minor,76,dev),"SM minor");
            check(a.attr(&threads,1,dev),"block limit");check(a.attr(&warp,10,dev),"warp");
            need(major==7&&minor==0&&threads>=64&&warp==32,"SM70 required");
            check(a.ctx_create(&ctx,0,dev),"cuCtxCreate");check(a.load(&module,cubin.data()),"cuModuleLoadData");
            check(a.function(&fn,module,"adaptive_frontier"),"cuModuleGetFunction");
            I local=0,shared=0;check(a.fn_attr(&local,3,fn),"local bytes");check(a.fn_attr(&shared,1,fn),"shared bytes");
            need(local>=0&&shared>=0,"scratch attributes");
            uint64_t scratch=2*64ULL*(64ULL*U(local)+U(shared));
            need(scratch<=cap-2*(input_cap+output_cap),"aggregate scratch cap");
            s.scratch_bound=scratch;
            for(auto& x:slots){
                check(a.alloc(&x.in,input_cap),"cuMemAlloc input");check(a.alloc(&x.out,output_cap),"cuMemAlloc output");
                check(a.pin(&x.hi,input_cap,0),"cuMemHostAlloc input");check(a.pin(&x.ho,output_cap,0),"cuMemHostAlloc output");
                check(a.stream_create(&x.stream,1),"cuStreamCreate");check(a.event_create(&x.event,2),"cuEventCreate");
            }
            s.device_bytes=s.pinned_bytes=2*(input_cap+output_cap);
        }catch(...){s.poisoned=true;cleanup();throw;}
    }
    ~State(){cleanup();}
    void cleanup() noexcept{
        if(s.closed)return;
        s.closed=true;
        if(!ctx)return;
        auto attempt=[&](I rc){if(rc){++s.cleanup_errors;return false;}return true;};
        if(owner!=std::this_thread::get_id()){s.quarantined=true;++s.cleanup_errors;return;}
        bool safe=attempt(a.ctx_sync());
        if(safe){
            for(auto& x:slots){
                if(x.event)attempt(a.event_destroy(x.event));
                if(x.stream)attempt(a.stream_destroy(x.stream));
                if(x.in)attempt(a.free(x.in));
                if(x.out)attempt(a.free(x.out));
                if(x.hi)attempt(a.unpin(x.hi));
                if(x.ho)attempt(a.unpin(x.ho));
            }
            if(module)attempt(a.unload(module));
        }else{s.quarantined=true;} // do not individually free uncertain DMA targets
        s.context_destroyed=attempt(a.ctx_destroy(ctx));ctx=nullptr;
        if(!s.context_destroyed)s.quarantined=true;
    }
    struct Operation final:ExternalEvent {
        std::shared_ptr<State> p;size_t slot;Packed wire;
        std::shared_ptr<std::vector<gav1_score_result>> results;
        bool started{},done{},retired{};
        Operation(std::shared_ptr<State> v,size_t i,Packed w,std::shared_ptr<std::vector<gav1_score_result>> r):
            p(std::move(v)),slot(i),wire(std::move(w)),results(std::move(r)){}
        ~Operation(){retire();}
        void start()override{
            p->owned();need(!p->s.poisoned&&!p->s.closed&&!started&&!retired,"CUDA event state");
            started=true;auto& x=p->slots[slot];auto& a=p->a;
            try{
                std::memcpy(x.hi,wire.input.data(),wire.input.size());
                check(a.h2d(x.in,x.hi,wire.input.size(),x.stream),"H2D");p->s.h2d+=wire.input.size();
                check(a.memset(x.out,255,wire.output,x.stream),"sentinel");p->s.sentinel_bytes+=wire.output;
                U count=wire.tickets.size();V args[]={&x.in,&x.out,&count};
                check(a.launch(p->fn,count,1,1,64,1,1,0,x.stream,args,nullptr),"kernel");++p->s.batches;p->s.candidates+=count;
                check(a.d2h(x.ho,x.out,wire.output,x.stream),"D2H");p->s.d2h+=wire.output;
                check(a.record(x.event,x.stream),"record");
            }catch(...){p->s.poisoned=true;throw;}
        }
        bool ready()override{
            p->owned();need(started&&!retired&&!p->s.poisoned,"CUDA query state");if(done)return true;
            auto& x=p->slots[slot];
            try{
                I rc=p->a.query(x.event);if(rc==600)return false;check(rc,"query");
                auto* b=static_cast<const uint8_t*>(x.ho);
                std::vector<gav1_score_result> tmp(wire.tickets.size());
                for(size_t i=0;i<wire.tickets.size();i++){
                    auto t=wire.tickets[i];const auto* q=b+t.offset;auto& z=tmp[i];
                    U e=get(q+4),sse=get(q+8);need(get(q)==i&&e<=INT32_MAX,"result identity/status");
                    z.error=I(e);
                    if(e){
                        U v=e-1,axis=v/(64*4096),vec=(v%(64*4096))/4096,rem=v%4096;
                        need(axis<=1&&vec<t.n&&rem>=1&&(rem-1)/128>=2&&(rem-1)/128<=31&&sse==UINT32_MAX,"arithmetic failure");
                    }else{
                        z.pixels=t.n*t.n;need(sse<=z.pixels*65025,"SSE range");z.sse=sse;
                        std::copy_n(q+12,z.pixels,z.recon);
                    }
                }
                *results=std::move(tmp);done=true;++p->s.completed;return true;
            }catch(...){p->s.poisoned=true;throw;}
        }
        void retire() noexcept override{
            if(retired)return;
            retired=true;
            if(started&&!done){p->s.poisoned=true;
                // Keep all allocations in the context until explicit
                // teardown proves DMA quiescence. No slot can be reused.
            }
            if(p->slots[slot].reserved){p->slots[slot].reserved=false;--p->reserved;}
        }
    };
};
CudaFrontier::CudaFrontier(const char* path):state_(std::make_shared<State>(path)){}
CudaFrontier::~CudaFrontier()=default;
FrontierBatch CudaFrontier::reserve(std::span<const gav1_score_group> g){
    auto& p=*state_;p.owned();need(!p.s.poisoned&&!p.s.closed,"provider state");
    if(p.reserved==p.slots.size())return {};
    auto wire=pack(g);
    auto i=size_t(std::find_if(p.slots.begin(),p.slots.end(),[](auto& x){return !x.reserved;})-p.slots.begin());
    auto r=std::make_shared<std::vector<gav1_score_result>>();
    FrontierBatch b{{},r,wire.input.size(),wire.output};
    b.event=std::make_shared<State::Operation>(state_,i,std::move(wire),r);
    p.slots[i].reserved=true;++p.reserved;p.s.peak_reserved=std::max(p.s.peak_reserved,p.reserved);return b;
}
CudaFrontierStats CudaFrontier::stats()const{state_->owned();return state_->s;}
void CudaFrontier::close(){auto& p=*state_;p.owned();need(!p.reserved,"live CUDA reservations");p.cleanup();need(p.s.context_destroyed&&!p.s.cleanup_errors&&!p.s.quarantined&&!p.s.poisoned,"CUDA cleanup/poison");}
}

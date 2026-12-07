// Independent actual driver/operation/DMA witness, no AV1 dependency.
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <chrono>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <thread>
using namespace hetero;
void need(bool b,const char* msg){if(!b)throw std::runtime_error(msg);}
void check(int rc,const char* msg){if(rc)throw std::runtime_error(std::string(msg)+":"+std::to_string(rc));}
struct Pool {
    CudaDriver a;void *ctx{},*s0{},*s1{},*e0{},*e1{},*e2{},*in{},*out{};
    uint64_t x{},y{};bool closed{};
    static constexpr size_t bytes=65536;
    void init(){
        check(a.init(0),"init");int d;check(a.dev(&d,0),"device");
        check(a.ctx_create(&ctx,0,d),"context");
        check(a.alloc(&x,bytes),"device x");check(a.alloc(&y,bytes),"device y");
        check(a.pin(&in,bytes,0),"pinned in");check(a.pin(&out,bytes,0),"pinned out");
        check(a.stream_create(&s0,1),"stream0");check(a.stream_create(&s1,1),"stream1");
        check(a.event_create(&e0,0),"timing begin");check(a.event_create(&e1,0),"H2D end");
        check(a.event_create(&e2,0),"D2H end");
    }
    bool close()noexcept{
        if(closed)return true;
        closed=true;
            if(!ctx)return true;
        // Never individually recycle buffers with uncertain DMA.
        bool safe=a.ctx_sync()==0;
        if(safe){
            auto ok=[&](int rc){safe=rc==0&&safe;};
            if(e0)ok(a.event_destroy(e0));
            if(e1)ok(a.event_destroy(e1));
            if(e2)ok(a.event_destroy(e2));
            if(s0)ok(a.stream_destroy(s0));
            if(s1)ok(a.stream_destroy(s1));
            if(x)ok(a.free(x));
            if(y)ok(a.free(y));
            if(in)ok(a.unpin(in));
            if(out)ok(a.unpin(out));
        }
        auto rc=a.ctx_destroy(ctx);ctx=nullptr;return safe&&rc==0;
    }
    ~Pool(){close();}
};
int main(){
    try{
        Pool p;p.init();
        auto* in=static_cast<uint8_t*>(p.in);auto* out=static_cast<uint8_t*>(p.out);
        for(size_t i=0;i<p.bytes;i++)in[i]=uint8_t((i*73+i/17)%251);
        std::memset(out,0,p.bytes);
        Credits one{};one[Resource::task_slots]=one[Resource::event_slots]=1;
        Credits total=one;total[Resource::task_slots]=total[Resource::event_slots]=2;
        // Pool allocation fixed and accounted once by external admitted
        // envelope; ledger here controls two outstanding operation slots.
        CreditLedger ledger(total);auto a=ledger.operation(1),b=ledger.operation(2);
        auto ta=ledger.admit(one,a),tb=ledger.admit(one,b);need(ta&&tb,"admit");
        auto query=[&](void* event){
            int rc=p.a.query(event);
            if(rc==600)return false;
            check(rc,"event query");return true;
        };
        CudaCompletion upload(a,[&]{
            check(p.a.record(p.e0,p.s0),"start event");check(p.a.h2d(p.x,p.in,p.bytes,p.s0),"H2D");
            check(p.a.record(p.e1,p.s0),"H2D event");
        },[&]{return query(p.e1);},[&]{return p.close();});
        CudaCompletion copy(b,[&]{
            check(p.a.wait_event(p.s1,p.e1,0),"actual cross-stream dependency");
            check(p.a.d2d(p.y,p.x,p.bytes,p.s1),"D2D");
            check(p.a.d2h(p.out,p.y,p.bytes,p.s1),"D2H");
            check(p.a.record(p.e2,p.s1),"D2H event");
        },[&]{return query(p.e2);},[&]{return p.close();});
        auto start=std::chrono::steady_clock::now();
        std::optional<CompletionProof> pa,pb;
        while(!pa||!pb){
            if(!pa)pa=upload.proof();
            if(!pb)pb=copy.proof();
            need(upload.poll()!=EventStatus::failed&&copy.poll()!=EventStatus::failed,"DMA event fail");
            need(std::chrono::steady_clock::now()-start<std::chrono::seconds(10),"DMA timeout");
            if(!pa||!pb)std::this_thread::yield();
        }
        need(pa->matches(a)&&pb->matches(b)&&!std::memcmp(in,out,p.bytes),"actual DMA exact");
        ledger.complete(*ta,*pa);ledger.complete(*tb,*pb);
        need(!ledger.live()&&ledger.used()==Credits{},"DMA credits");
        float up=0,end=0;
        check(p.a.elapsed(&up,p.e0,p.e1),"upload timing");
        check(p.a.elapsed(&end,p.e0,p.e2),"dependent chain timing");
        need(up>=0&&end>=up,"driver event time");
        need(p.close(),"DMA teardown");
        std::cout<<"{\"h2d_bytes\":65536,\"d2d_bytes\":65536,\"d2h_bytes\":65536,\"device_bytes\":131072,\"pinned_bytes\":131072,\"h2d_event_ms\":"<<up
            <<",\"chain_event_ms\":"<<end<<",\"actual_cross_stream_wait\":true,\"proofs\":2,\"exact\":true,\"terminal_credits_zero\":true,\"context_destroyed\":true}\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}

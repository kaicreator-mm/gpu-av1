// Test-only bounded CPU/GPU projection consumer ABI. No new scheduler.
#include "sparse_batch.hpp"
#include "proposal_session.hpp"
#include "inverse.cu"
#include <chrono>
#include <thread>
using namespace gav1::r5::tx;using namespace hetero;
namespace {
void need(bool b,const char* msg){if(!b)throw std::logic_error(msg);}
Result reference(const Block& b){
    std::array<int,IN> in{};std::array<int,OUT> out{};unsigned n=b.coeff.tx_size,t=std::min(n,32u);
    in[0]=n;in[1]=b.qindex;in[2]=b.ordinal;
    need(gav1_coeff_unpack(&b.coeff,in.data()+3,t*t)==GAV1_OK,"CPU unpack");
    for(unsigned i=0;i<n*n;++i)in[1027+i]=b.prediction[i];
    inverse_one(in.data(),out.data(),0);
    Result r{};r.ordinal=out[0];r.status=out[1];
    if(!r.status){r.sse=0;for(unsigned i=0;i<n*n;++i){int v=out[5122+i];need(v>=0&&v<=255,"CPU pixel");r.recon.push_back(v);int d=int(b.source[i])-v;r.sse+=d*d;}}
    return r;
}
gav1_sparse_coeff project_cpu(const Block& b){
    constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
    gav1_sparse_coeff c{};c.tx_size=b.coeff.tx_size;int n=c.tx_size;
    for(int k=0;k<16;++k){
        int u=scan[k]%32,v=scan[k]/32;long long sum=0;
        for(int y=0;y<n;++y)for(int x=0;x<n;++x){
            int bx=u?co((2*x+1)*u*64/n):co(32),by=v?co((2*y+1)*v*64/n):co(32);
            sum+=static_cast<long long>(int(b.source[y*n+x])-int(b.prediction[y*n+x]))*bx*by;
        }
        auto num=sum*256*(n/16),den=static_cast<long long>(n)*n*4096*4096*(k?AC[b.qindex]:DC[b.qindex]);
        auto q=num>=0?(num+den/2)/den:-((-num+den/2)/den);long long cap=k?63:1023;
        c.scan[k]=std::clamp(q,-cap,cap);if(c.scan[k])c.eob=k+1;
    }return c;
}

struct Request {uint32_t n,qindex,ordinal;const uint8_t* source;const uint8_t* prediction;};
struct Response {gav1_sparse_coeff coeff;uint32_t ordinal,status;int32_t sse;uint8_t* recon;size_t capacity;};
struct Bridge {
    gav1::r5::tx::test::ProposalSession session;
    std::unique_ptr<Batch> batch;std::unique_ptr<CreditLedger> ledger;uint64_t epoch{};
    explicit Bridge(const char* cubin){
        if(!cubin)return;
        ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;
        p.admitted[Resource::device_bytes]=64*1024*1024;p.admitted[Resource::scratch_bytes]=32*1024*1024;
        p.admitted[Resource::host_bytes]=p.admitted[Resource::pinned_bytes]=8*1024*1024;
        p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=1;
        batch=std::make_unique<Batch>(p,64,cubin,true);ledger=std::make_unique<CreditLedger>(batch->work_credits());
    }
};
}
extern "C" int r5_b04_bridge_open(const char* cubin,void** out){
    if(!out||*out)return 1;
    try{*out=new Bridge(cubin);return 0;}catch(...){return 2;}
}
extern "C" int r5_b04_bridge_run(void* handle,const Request* in,Response* out,size_t count){
    if(!handle||!in||!out||!count||count>64)return 1;
    auto& b=*static_cast<Bridge*>(handle);
    if(!b.session.owner())return 1;
    std::optional<Ticket> admitted;
    bool started=false;
    try{
        std::array<Block,64> blocks{};std::array<Result,64> results{};std::array<gav1_sparse_coeff,64> proposed{};
        Credits charge{};charge[Resource::task_slots]=charge[Resource::event_slots]=1;
        for(size_t i=0;i<count;++i){
            auto& a=in[i];auto& z=blocks[i];
            if((a.n!=16&&a.n!=32&&a.n!=64)||!a.source||!a.prediction||a.qindex<128||a.qindex>240||(a.qindex-128)%16||!out[i].recon||out[i].capacity<a.n*a.n)return 1;
            for(size_t j=0;j<i;++j)if(in[j].ordinal==a.ordinal)return 1;
            z.coeff.tx_size=a.n;z.qindex=a.qindex;z.ordinal=a.ordinal;z.source={a.source,a.n*a.n};z.prediction={a.prediction,a.n*a.n};charge[Resource::host_bytes]+=a.n*a.n+sizeof(gav1_sparse_coeff);
        }
        if(!b.session.begin())return 1;
        started=true;
        if(b.batch){
            auto op=b.ledger->operation(++b.epoch);admitted=b.ledger->admit(charge,op);need(bool(admitted),"bridge budget");
            for(size_t i=0;i<count;++i)results[i].recon.reserve(blocks[i].source.size());
            auto event=b.batch->submit(op,{blocks.data(),count},{results.data(),count},{proposed.data(),count});
            auto end=std::chrono::steady_clock::now()+std::chrono::seconds(20);
            for(;;){
                if(auto proof=event->proof()){b.ledger->complete(*admitted,*proof);admitted.reset();break;}
                if(event->poll()==EventStatus::failed||std::chrono::steady_clock::now()>=end)throw std::runtime_error("bridge completion");
                std::this_thread::yield();
            }
        }else{
            for(size_t i=0;i<count;++i){proposed[i]=project_cpu(blocks[i]);auto z=blocks[i];z.coeff=proposed[i];results[i]=reference(z);}
        }
        for(size_t i=0;i<count;++i){auto& x=results[i];need(x.ordinal==in[i].ordinal&&((x.status&&x.recon.empty()&&x.sse==-1)||(!x.status&&x.recon.size()==blocks[i].source.size()&&x.sse>=0)),"bridge result");}
        for(size_t i=0;i<count;++i){auto& z=out[i];auto& x=results[i];z.coeff=proposed[i];z.ordinal=x.ordinal;z.status=x.status;z.sse=x.sse;if(!x.status)std::memcpy(z.recon,x.recon.data(),x.recon.size());}
        need(b.session.finish(true),"bridge completion state");return 0;
    }catch(...){
        if(admitted){try{b.ledger->quarantine(*admitted);}catch(...){}}
        if(started)b.session.finish(false);
        return 2;
    }
}
extern "C" int r5_b04_bridge_close(void* handle){
    if(!handle)return 1;
    auto* raw=static_cast<Bridge*>(handle);
    if(!raw->session.close())return 1;
    std::unique_ptr<Bridge> b(raw);
    try{bool safe=!b->batch||b->batch->close();return safe&&(!b->ledger||b->ledger->live()==0)?0:2;}catch(...){return 2;}
}

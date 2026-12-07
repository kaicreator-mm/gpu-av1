#include "gav1/score.h"
#include "gav1/executor.hpp"
#include <algorithm>
#include <array>
#include <atomic>
#include <condition_variable>
#include <cstring>
#include <dlfcn.h>
#include <memory>
#include <mutex>
#include <sched.h>
#include <stdexcept>
#include <thread>
#include <vector>
namespace {
using Inverse=int(*)(const int*,int*,unsigned,int);
void need(bool b){if(!b)throw std::runtime_error("score pool contract");}
struct Library {
    void* handle{};
    Inverse inverse{};
    explicit Library(const char* path){
        handle=dlopen(path,RTLD_NOW|RTLD_LOCAL);
        if(!handle)throw std::runtime_error("algorithm load");
        inverse=reinterpret_cast<Inverse>(dlsym(handle,"inverse_native_on_cpu"));
        if(!inverse){dlclose(handle);throw std::runtime_error("algorithm symbol");}
    }
    ~Library(){dlclose(handle);}
};
struct Group {
    unsigned count{},q{},n{};
    std::array<uint8_t,4096> src{},pred{};
    std::array<gav1_sparse_coeff,2> coeff{};
    std::array<gav1_score_result,2> result{};
};
}
struct gav1_score_pool {
    Library library;
    std::vector<int> cpus;
    gav1::Executor executor;
    std::atomic<unsigned> assigned{};
    std::mutex m;
    std::condition_variable cv;
    std::thread owner;
    std::array<Group,12> groups{};
    size_t count{},next{},published{};
    uint64_t generation{};
    bool active{},done{},fault{},stop{};
    gav1_score_stats stats{};
    gav1_score_pool(const char* path,std::vector<int> allowed):
        library(path),cpus(std::move(allowed)),executor(cpus.size(),12){
        owner=std::thread([this]{loop();});
    }
    ~gav1_score_pool(){
        {std::lock_guard l(m);stop=true;cv.notify_all();}
        if(owner.joinable())owner.join();
    }
    void compute(Group& g){
        thread_local int cpu=-1;
        if(cpu<0){
            unsigned i=assigned.fetch_add(1);need(i<cpus.size());cpu=cpus[i];
            cpu_set_t one;CPU_ZERO(&one);CPU_SET(cpu,&one);need(sched_setaffinity(0,sizeof one,&one)==0);
        }
        // Private worker ABI buffers; two coefficient hypotheses share
        // source/prediction at the provider boundary.
        std::array<int,2*5123> in{};
        std::array<int,2*9218> out{};
        unsigned n=g.n,len=n*n,s=std::min(n,32u);
        for(unsigned i=0;i<g.count;i++){
            int* a=in.data()+i*5123;a[0]=n;a[1]=g.q;a[2]=i;
            need(gav1_coeff_unpack(&g.coeff[i],a+3,s*s)==GAV1_OK);
            for(unsigned j=0;j<len;j++)a[1027+j]=g.pred[j];
        }
        need(library.inverse(in.data(),out.data(),g.count,cpu)==0);
        for(unsigned i=0;i<g.count;i++){
            auto* a=out.data()+i*9218;auto& r=g.result[i];r={};
            need(a[0]==int(i)&&a[1]>=0);r.error=a[1];
            if(r.error){
                int v=r.error-1,axis=v/(64*4096),vec=(v%(64*4096))/4096,rem=v%4096;
                need(axis<=1&&vec<int(n)&&rem>=1&&(rem-1)/128>=2&&(rem-1)/128<=31);
                continue;
            }
            r.pixels=len;
            for(unsigned j=0;j<len;j++){int v=a[5122+j];need(v>=0&&v<=255);r.recon[j]=v;int d=int(g.src[j])-v;r.sse+=d*d;}
        }
    }
    void loop(){
        std::unique_lock l(m);
        for(;;){
            cv.wait(l,[&]{return stop||(active&&!done);});
            if(stop)return;
            size_t n=count;l.unlock();
            bool failed=false;gav1::RuntimeStats s;
            try{
                std::vector<gav1::ExecutionTask> graph;graph.reserve(n);
                for(size_t i=0;i<n;i++)graph.push_back({{{},[&,i]{compute(groups[i]);},[&,i]{
                    std::lock_guard guard(m);need(published==i);++published;cv.notify_all();
                }},{}});
                s=executor.run(graph);
            }catch(...){failed=true;}
            l.lock();fault=failed;done=true;
            if(!failed){
                stats.peak_in_flight=std::max(stats.peak_in_flight,uint32_t(s.peak_in_flight));
                if(!std::is_sorted(s.completion_order.begin(),s.completion_order.end()))++stats.reordered_waves;
            }
            cv.notify_all();
        }
    }
};
extern "C" gav1_status gav1_score_create(const char* path,const int* cpus,size_t n,gav1_score_pool** out){
    if(!path||!cpus||!out||*out||n<1||n>3)return GAV1_INVALID;
    try{
        cpu_set_t mask;CPU_ZERO(&mask);need(sched_getaffinity(0,sizeof mask,&mask)==0);
        std::vector<int> allowed;
        for(size_t i=0;i<n;i++){int c=cpus[i];need(c>=0&&c<CPU_SETSIZE&&CPU_ISSET(c,&mask)&&std::find(allowed.begin(),allowed.end(),c)==allowed.end());allowed.push_back(c);}
        auto p=std::make_unique<gav1_score_pool>(path,std::move(allowed));*out=p.release();return GAV1_OK;
    }catch(const std::bad_alloc&){return GAV1_NO_MEMORY;}catch(...){return GAV1_INVALID;}
}
extern "C" gav1_status gav1_score_submit(gav1_score_pool* p,const gav1_score_group* g,size_t n,uint64_t* ticket){
    if(!p||!g||!ticket||n<1||n>12)return GAV1_INVALID;
    try{
        std::lock_guard l(p->m);need(!p->active&&!p->fault&&p->generation!=UINT64_MAX);
        uint64_t bytes=0,candidates=0;
        for(size_t i=0;i<n;i++){
            const auto& a=g[i];unsigned tx=a.coeff[0].tx_size;
            need(a.count>=1&&a.count<=2&&a.qindex==208&&(tx==16||tx==32||tx==64)&&a.pixels==tx*tx&&a.source&&a.prediction);
            auto& b=p->groups[i];b.count=a.count;b.n=tx;b.q=a.qindex;
            for(unsigned j=0;j<a.count;j++){
                auto& c=a.coeff[j];std::array<int32_t,1024> dense{};unsigned s=std::min(tx,32u);
                need(c.tx_size==tx&&c.eob>=2&&gav1_coeff_unpack(&c,dense.data(),s*s)==GAV1_OK);
                b.coeff[j]=c;
            }
            std::copy_n(a.source,a.pixels,b.src.begin());std::copy_n(a.prediction,a.pixels,b.pred.begin());
            bytes+=2*a.pixels+a.count*sizeof(gav1_sparse_coeff);candidates+=a.count;
        }
        p->count=n;p->next=p->published=0;p->done=false;p->active=true;++p->generation;
        ++p->stats.waves;p->stats.groups+=n;p->stats.candidates+=candidates;p->stats.input_payload_bytes+=bytes;
        *ticket=p->generation;p->cv.notify_all();return GAV1_OK;
    }catch(...){return GAV1_INVALID;}
}
extern "C" gav1_status gav1_score_consume(gav1_score_pool* p,uint64_t t,size_t i,gav1_score_result* out,size_t cap){
    if(!p||!out)return GAV1_INVALID;
    try{
        std::unique_lock l(p->m);need(p->active&&t==p->generation&&i==p->next&&i<p->count&&cap>=p->groups[i].count);
        p->cv.wait(l,[&]{return p->fault||p->published>i||p->done;});
        if(i+1==p->count)p->cv.wait(l,[&]{return p->done;});
        need(!p->fault&&p->published>i);
        if(!p->done)++p->stats.early_groups;
        auto& g=p->groups[i];std::copy_n(g.result.begin(),g.count,out);
        for(unsigned j=0;j<g.count;j++)p->stats.result_payload_bytes+=16+g.result[j].pixels;
        if(++p->next==p->count)p->active=false;
        return GAV1_OK;
    }catch(...){return GAV1_INVALID;}
}
extern "C" gav1_status gav1_score_get_stats(gav1_score_pool* p,gav1_score_stats* out){
    if(!p||!out)return GAV1_INVALID;
    std::lock_guard l(p->m);if(p->active||p->fault)return GAV1_INVALID;*out=p->stats;return GAV1_OK;
}
extern "C" void gav1_score_destroy(gav1_score_pool* p){delete p;}

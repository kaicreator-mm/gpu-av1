// Actual fixed-input AV1 inverse/SSE work on two source/reference frames.
// The standalone qualification driver uses a separately pinned existing
// native algorithm library. No Python invocation on worker threads.
#include "gav1/runtime.hpp"
#include "gav1/executor.hpp"
#include "gav1/continuous.hpp"
#include "gav1/residency.hpp"
#include "gav1/core.hpp"
#include "host_event.hpp"
#include <dlfcn.h>
#include <algorithm>
#include <atomic>
#include <sched.h>
#include <array>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>
using namespace gav1;
using Fn=int(*)(const int*,int*,unsigned,int);
void need(bool b,const char* s){if(!b)throw std::runtime_error(s);}
std::vector<uint8_t> read(const char* p){
    std::ifstream f(p,std::ios::binary);need(bool(f),"input");return {std::istreambuf_iterator<char>(f),{}};
}
struct Work{TaskId id{};std::vector<uint8_t> src,pred;NumericResult result{};std::array<int,16> q{};};
int main(int argc,char**argv){
    try{
        need(argc==5||(argc==6&&(std::string(argv[5])=="--continuous"||std::string(argv[5])=="--event-provider")),"usage: runtime_real native.so source4.yuv reference.yuv out [--continuous]");
        bool continuous=argc==6;bool external=continuous&&std::string(argv[5])=="--event-provider";
        auto raw=read(argv[2]),ref=read(argv[3]);constexpr size_t frame=3110400;
        need(raw.size()==4*frame&&ref.size()==frame,"input shape");
        void* lib=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);need(lib!=nullptr,"algorithm library");
        auto fn=reinterpret_cast<Fn>(dlsym(lib,"inverse_native_on_cpu"));need(fn!=nullptr,"algorithm symbol");
        std::vector<Work> work;
        for(unsigned sb=0;sb<4;sb++){
            for(unsigned p=0;p<3;p++)for(unsigned variant=0;variant<2;variant++){
                Work w;unsigned n=p?32:64,pw=p?960:1920,x=sb*n;
                size_t offset=p==0?0:p==1?2073600:2592000;
                for(unsigned row=0;row<n;row++){
                    size_t k=offset+row*pw+x;
                    w.src.insert(w.src.end(),raw.begin()+frame+k,raw.begin()+frame+k+n);
                    w.pred.insert(w.pred.end(),ref.begin()+k,ref.begin()+k+n);
                }
                w.id.frame=1;w.id.reference=0;w.id.source={1,1,sb*3+p};w.id.prediction={0,1,sb*3+p};
                w.id.sb=sb;w.id.ordinal=work.size();w.id.variant=1;w.id.policy=variant+1;
                w.id.leaf_x=2*sb;w.id.leaf_size=64;w.id.tx_size=n;w.id.plane=p;w.id.qindex=208;
                w.q[0]=int(sb)-2;w.q[1]=variant?2:-1;w.q[3]=int(p)+1;
                work.push_back(std::move(w));
            }
        }
        std::atomic<unsigned> pool_assigned{0};
        auto run=[&](unsigned workers,Executor* executor=nullptr,Continuous* pipeline=nullptr,bool events=false){
            cpu_set_t allowed;CPU_ZERO(&allowed);need(sched_getaffinity(0,sizeof allowed,&allowed)==0,"affinity");
            std::vector<int> cpus;for(int c=0;c<CPU_SETSIZE;c++)if(CPU_ISSET(c,&allowed))cpus.push_back(c);
            need(cpus.size()>=workers,"worker CPU count");
            std::atomic<unsigned> assigned{0};
            auto transport=events?std::make_unique<test_transport::Service>():nullptr;
            CandidateArena arena(work.size(),1024*1024);std::vector<CandidateHandle> handles;
            for(auto& w:work){handles.push_back(arena.reserve(w.id,std::span(&w.id,1)));arena.begin(handles.back());}
            std::vector<RuntimeTask> tasks;std::vector<uint8_t> result;
            Residency registry(24,{65536,0,0});
            std::vector<std::array<Replica,2>> handles_by_group;
            if(pipeline){
                for(size_t i=0;i<work.size();i+=2){
                    auto& w=work[i];need(w.src==work[i+1].src&&w.pred==work[i+1].pred,"shared operands");
                    auto g=i/2;
                    auto a=registry.reserve({1,1,g*2+1,1},Location::host,w.src.size(),g*2+1);
                    auto b=registry.reserve({1,0,g*2+2,1},Location::host,w.pred.size(),g*2+2);
                    registry.publish(a,g*2+1);registry.publish(b,g*2+2);handles_by_group.push_back({a,b});
                }
            }
            size_t registered=registry.used()[0];
            for(size_t i=0;i<work.size();i++)tasks.push_back({{},[&,i]{
                auto& w=work[i];unsigned n=w.id.tx_size;auto& r=w.result;r={};
                r.coeff.tx_size=n;r.coeff.eob=4;r.pixels=n*n;
                for(unsigned k=0;k<16;k++)r.coeff.scan[k]=w.q[k];
                // Existing inverse_native uses a CPU0-bound OpenMP contract.
                // Worker-specific entrypoint is exact and uses private ABI buffers.
                thread_local int cpu=-1;
                if(cpu<0){unsigned slot=executor?pool_assigned.fetch_add(1):assigned.fetch_add(1);need(slot<workers,"worker assignment");cpu=cpus[slot];
                    cpu_set_t one;CPU_ZERO(&one);CPU_SET(cpu,&one);need(sched_setaffinity(0,sizeof one,&one)==0,"worker affinity");}
                std::array<int,5123> in{};std::array<int,9218> out{};
                constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
                in[0]=n;in[1]=208;in[2]=i;for(unsigned k=0;k<16;k++)in[3+scan[k]]=w.q[k];
                for(unsigned k=0;k<n*n;k++)in[1027+k]=(pipeline?work[i/2*2].pred:w.pred)[k];
                need(fn(in.data(),out.data(),1,cpu)==0&&out[0]==int(i)&&out[1]==0,"native worker inverse");
                for(unsigned k=0;k<n*n;k++){
                    int v=out[5122+k];need(v>=0&&v<=255,"recon range");
                    r.recon[k]=v;int d=int((pipeline?work[i/2*2].src:w.src)[k])-v;r.sse+=d*d;
                }
            },[&,i]{
                auto& w=work[i];auto h=handles[i];arena.publish(h,w.result);
                const auto& r=arena.acquire(h,w.id);
                for(unsigned k=0;k<8;k++)result.push_back((r.sse>>(8*k))&255);
                result.insert(result.end(),r.recon.begin(),r.recon.begin()+r.pixels);
                arena.complete(h,w.id);arena.release(h);
            }});
            auto st=std::chrono::steady_clock::now();RuntimeStats stats;
            if(pipeline){
                try {
                for(size_t i=0;i<tasks.size();i++){
                    auto pair=handles_by_group[i/2];
                    auto c=std::move(tasks[i].commit);
                    Job job{{},work[i].src.size()+work[i].pred.size()+sizeof(NumericResult),std::move(tasks[i].compute),[&,i,pair,c=std::move(c)]{
                        c();
                        registry.end_read(pair[0],i+1);registry.end_read(pair[1],i+1);
                        if(i%2){registry.retire(pair[0]);registry.retire(pair[1]);}
                    }};
                    // Read leases are admitted before submission and held
                    // through computation/commit. Retry only on capacity.
                    registry.begin_read(pair[0],i+1);registry.begin_read(pair[1],i+1);
                    if(events&&i%2){job.external=std::make_shared<test_transport::Event>(*transport,std::move(job.compute));job.compute={};}
                    uint64_t ticket=0;
                    while(!pipeline->submit(std::move(job),ticket))need(pipeline->progress(true),"backpressure progress");
                    need(ticket==i+1,"ticket identity");
                    if(events)pipeline->progress(false);
                }
                pipeline->drain();auto q=pipeline->stats();
                need(registry.live()==0&&q.committed==24&&q.admitted==24&&q.computed==24&&q.peak_live<=4&&(!events?q.backpressure>0:q.external_started==12&&q.external_completed==12),"continuous retirement");
                arena.finish();
                std::cout<<"{\"continuous\":true,\"tasks\":"<<q.committed<<",\"peak_live\":"<<q.peak_live<<",\"peak_running\":"<<q.peak_running<<",\"backpressure\":"<<q.backpressure<<",\"peak_declared_bytes\":"<<q.peak_bytes<<",\"registered_operand_bytes\":"<<registered<<",\"external_started\":"<<q.external_started<<",\"external_completed\":"<<q.external_completed<<",\"peak_external\":"<<q.peak_external<<",\"registry_live\":"<<registry.live()<<"}\n";
                return result;
                } catch(...) { pipeline->cancel(); registry.poison(); throw; }
            }else if(executor){
                std::vector<ExecutionTask> graph;
                for(auto& t:tasks)graph.push_back({std::move(t),{}});
                stats=executor->run(graph);
            }else stats=run_ready_graph(tasks,workers,24);
            auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-st).count();
            arena.finish();need(stats.commit_order.size()==24&&stats.tasks==24,"commit count");
            for(unsigned i=0;i<24;i++)need(stats.commit_order[i]==i,"commit order");
            std::cout<<"{\"workers\":"<<workers<<",\"tasks\":"<<stats.tasks<<",\"peak_in_flight\":"<<stats.peak_in_flight<<",\"wall_ns\":"<<ns<<",\"arena_bytes\":"<<arena.allocated_bytes()<<",\"completion_order\":[";
            for(size_t i=0;i<stats.completion_order.size();i++)std::cout<<(i?",":"")<<stats.completion_order[i];
            std::cout<<"]}\n";return result;
        };
        auto serial=run(1);
        Executor executor(2,24);
        auto parallel=run(2,&executor),repeated=run(2,&executor);
        need(serial==parallel&&serial==repeated&&!executor.poisoned(),"parallel exact");
        if(continuous){Continuous pipeline(external?1:2,4,65536);auto live=run(2,nullptr,&pipeline,external);need(live==serial&&!pipeline.poisoned(),"continuous exact");}
        std::ofstream f(argv[4],std::ios::binary);f.write(reinterpret_cast<const char*>(serial.data()),serial.size());need(bool(f),"output");
        dlclose(lib);return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}

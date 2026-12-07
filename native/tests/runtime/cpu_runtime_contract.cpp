#include "hetero/cpu_runtime.hpp"
#include "hetero/host_profile.hpp"
#include <atomic>
#include <cstring>
#include <iostream>
#include <sched.h>
#include <stdexcept>
#include <thread>
using namespace hetero;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
template<class F>void reject(F&& f){bool yes=false;try{f();}catch(const std::logic_error&){yes=true;}need(yes,"expected failure");}
ResourceProfile profile(){
    HostPolicy p{};p.ceilings[Resource::cpu_lanes]=16;p.ceilings[Resource::host_bytes]=64*1024*1024;
    p.ceilings[Resource::task_slots]=p.ceilings[Resource::event_slots]=4;p.reserve_bytes=256*1024*1024;
    return admit_host(discover_host(1),p);
}
int main(){try{
    auto p=profile();need(p.admitted[Resource::cpu_lanes]&&p.admitted[Resource::host_bytes]>=32*1024*1024,"host budget");
    const auto owner=std::this_thread::get_id();
    std::array<std::atomic<int>,6> results{};
    std::atomic<bool> release{false};
    auto handler=CpuImplementation{1,[&](int cpu,std::span<const DataAccess> a,std::span<const std::byte> b){
        need(std::this_thread::get_id()!=owner&&sched_getcpu()==cpu,"worker affinity/owner");
        int n{};need(b.size()==sizeof n&&a.size()==1,"copied shape");std::memcpy(&n,b.data(),sizeof n);
        need(n>=0&&n<6&&a[0].data.object==uint64_t(n+1),"copied identity");
        if(n==0)while(!release.load())std::this_thread::yield();
        if(n==4)throw std::runtime_error("injected worker failure");
        results[n].store(n+1);
    }};
    Credits c{};c[Resource::host_bytes]=1024;c[Resource::task_slots]=c[Resource::event_slots]=1;
    CpuRuntime run(p,{4,sizeof(int),1},16*1024*1024,{handler});
    std::vector<int> committed;committed.reserve(6);
    auto submit=[&](int n){
        DataAccess a{{1,uint64_t(n+1),1},0,4,true};
        int local=n;
        auto ok=run.submit({uint64_t(n+1),1,c,std::span(&a,1),std::as_bytes(std::span(&local,1)),[&,n]{
            need(std::this_thread::get_id()==owner&&results[n].load()==n+1,"actual commit visibility");
            committed.push_back(n);
        }});
        local=-1;a.data.object=99;return ok;
    };
    // Prevent blocked worker on exception: always open gate before checks.
    bool full=true;for(int n=0;n<4;n++)full=submit(n)&&full;
    bool pressure=!submit(5);bool no_commit=!run.progress(false);release=true;
    need(full&&pressure&&no_commit&&run.live()==4,"bounded queue and ordered commit");
    run.drain();need(committed==std::vector<int>({0,1,2,3})&&run.charged()==Credits{},"ordered completion and retirement");
    need(submit(4)&&submit(5),"fault batch admission");
    reject([&]{run.drain();});
    need(run.poisoned()&&run.live()==0&&run.charged()!=Credits{}&&committed.size()==4,"fault no commit; quarantine");
    reject([&]{submit(5);});
    auto ps=run.provider_stats();need(ps.submitted==6&&ps.completed==5&&ps.failed==1&&ps.workers==p.cpu_ids.size(),"actual worker counts");
    std::cout<<"workers="<<ps.workers<<" bounded pressure, ordered commit, fault quiescence and quarantine PASS\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

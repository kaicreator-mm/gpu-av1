#include "hetero/cpu_runtime.hpp"
#include "hetero/host_pool.hpp"
#include "hetero/host_profile.hpp"
#include <atomic>
#include <chrono>
#include <thread>
#include <iostream>
#include <stdexcept>
using namespace hetero;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
int main(){try{
    HostPolicy policy{};policy.ceilings[Resource::cpu_lanes]=16;policy.ceilings[Resource::host_bytes]=64*1024*1024;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=4;policy.reserve_bytes=256*1024*1024;
    auto p=admit_host(discover_host(1),policy);need(p.admitted[Resource::cpu_lanes]&&p.admitted[Resource::host_bytes]>=32*1024*1024,"host");
    HostPool pool(p,1,64);
    std::weak_ptr<HostPool::Lease> weak;
    bool committed=false;unsigned selected=0;std::atomic<int> producer{},consumer{};
    {
        CpuRuntime run(p,{4,8,1},16*1024*1024+pool.reserved_bytes(),
            {{1,[&](int,std::span<const DataAccess>,std::span<const std::byte>){++producer;}},
             {2,[&](int,std::span<const DataAccess>,std::span<const std::byte>){++consumer;throw std::runtime_error("injected release fault");}}});
        auto lease=pool.acquire();weak=lease;need(lease&&!pool.acquire(),"pool exhaustion");
        Credits w{},keep{},r{};w[Resource::task_slots]=w[Resource::event_slots]=1;keep[Resource::task_slots]=1;r=w;
        DataAccess a{{1,1,1},0,64,true},b{{1,1,1},0,64,false};
        CpuRetainedRequest req{1,1,2,2,a.data,w,keep,r,std::span(&a,1),{},std::span(&b,1),
            [&]{++selected;return std::vector<std::byte>{};},[&]{committed=true;},lease};
        need(run.submit_retained(req),"retained admit");lease.reset();req.backing.reset();
        bool rejected=false;try{run.drain();}catch(const std::logic_error&){rejected=true;}
        need(rejected&&run.poisoned()&&!run.live()&&run.charged()!=Credits{}&&!committed&&selected==1&&producer==1&&consumer==1,"release failure quarantine");
        need(!weak.expired()&&pool.live()==1&&!pool.acquire(),"quarantined backing must remain");
    }
    need(weak.expired()&&!pool.live()&&pool.acquire(),"backing reusable after teardown");
    bool invalid=false;try{HostPool bad(p,SIZE_MAX,64);}catch(const std::logic_error&){invalid=true;}
    need(invalid,"overflow denied");
    std::cout<<"actual release fault, quiescence, quarantined lease and post-teardown reuse PASS\n";
    // Independent retained consumer must not wait behind an unrelated
    // ordinary commit head. Use two admitted logical lanes if available.
    policy.allow_smt=true;auto parallel=admit_host(discover_host(2),policy);
    if(parallel.cpu_ids.size()>=2){
        std::atomic<bool> gate=false,entered=false;
        bool ordinary=false,retained=false;
        HostPool buffers(parallel,1,64);
        CpuRuntime run(parallel,{4,8,1},16*1024*1024+buffers.reserved_bytes(),
          {{1,[&](int,std::span<const DataAccess>,std::span<const std::byte>){
                entered=true;while(!gate.load())std::this_thread::yield();
            }},
           {2,[](int,std::span<const DataAccess>,std::span<const std::byte>){}},
           {3,[](int,std::span<const DataAccess>,std::span<const std::byte>){} }});
        struct Unblock {std::atomic<bool>& gate;~Unblock(){gate=true;}} unblock{gate};
        Credits w{};w[Resource::task_slots]=w[Resource::event_slots]=1;
        DataAccess a{{1,1,1},0,64,true},b{{1,2,1},0,64,true},c{{1,2,1},0,64,false};
        need(run.submit({1,1,w,std::span(&a,1),{},[&]{ordinary=true;}}),"ordinary head");
        const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);
        while(!entered&&std::chrono::steady_clock::now()<deadline)std::this_thread::yield();
        need(entered,"ordinary actually running");
        auto lease=buffers.acquire();Credits keep{};keep[Resource::task_slots]=1;
        CpuRetainedRequest req{2,2,3,3,b.data,w,keep,w,std::span(&b,1),{},std::span(&c,1),
          []{return std::vector<std::byte>{};},[&]{retained=true;},lease};
        need(run.submit_retained(req),"independent retained chain");
        req.backing.reset();lease.reset();
        while(!retained&&std::chrono::steady_clock::now()<deadline){
            if(!run.progress(false))std::this_thread::yield();
        }
        need(retained&&!ordinary&&!buffers.live()&&run.live()==1,"retained progress behind blocked ordinary head");
        gate=true;run.drain();need(ordinary&&run.charged()==Credits{},"ordinary then completes");
        std::cout<<"two admitted logical lanes: retained release progressed while ordinary head blocked PASS\n";
    }else std::cout<<"head-blocking physical witness NOT_RUN: fewer than two admitted lanes\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

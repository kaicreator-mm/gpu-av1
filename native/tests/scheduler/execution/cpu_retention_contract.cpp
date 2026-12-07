#include "hetero/cpu_graph.hpp"
#include "hetero/host_profile.hpp"
#include <atomic>
#include <chrono>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <thread>
using namespace hetero;
namespace {
void need(bool b,const char* msg){if(!b)throw std::runtime_error(msg);}
uint64_t get(std::span<const std::byte> b){need(b.size()==8,"read");uint64_t x;std::memcpy(&x,b.data(),8);return x;}
void put(std::span<std::byte> b,uint64_t x){need(b.size()==8,"write");std::memcpy(b.data(),&x,8);}
}
int main(){try{
    auto before=discover_host(1);HostPolicy h{};h.reserve_bytes=256*1024*1024;h.allow_smt=true;
    h.ceilings[Resource::host_bytes]=64*1024*1024;h.ceilings[Resource::cpu_lanes]=2;
    h.ceilings[Resource::task_slots]=4;h.ceilings[Resource::event_slots]=2;
    auto p=admit_host(before,h);
    if(p.cpu_ids.size()!=2){std::cout<<"two_lane_NOT_RUN\n";return 77;}
    uint64_t seed=13;std::array<Id,1> loc{1};
    DataVersion init{1,100,1};GraphInput input{init,std::as_bytes(std::span(&seed,1))};
    std::vector<PlanData> data{{init,8,loc,true}};
    std::array<std::array<DataAccess,2>,4> a{};
    std::vector<PlanTask> tasks;
    PlanStorage storage{1,Location::host,40};PlanDevice dev{1,DeviceKind::cpu,1,2};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Variant variant{{1,1,1,1,DeviceKind::cpu,1,1,false,false,false,c},{100000,CostKind::conservative}};
    // Both producers before both release tasks in S02's deterministic
    // topological order. Independent releases have their own exact proof.
    for(size_t i=0;i<4;++i){
        Id id=i+1;DataVersion out{1,id,1},in=i<2?init:DataVersion{1,id-2,1};
        data.push_back({out,8,{},true});a[i]={DataAccess{in,0,8,false},DataAccess{out,0,8,true}};
        tasks.push_back({{id,1,0,0,{},a[i],1},1,std::span(&variant,1),{}});
    }
    Credits kept{};kept[Resource::task_slots]=1;
    std::array<GraphRetention,2> retention{{{1,3,{1,1,1},kept},{2,4,{1,2,1},kept}}};
    PlanRequest req{p,1,std::span(&dev,1),std::span(&storage,1),data,{},tasks,{}};
    std::atomic<unsigned> entered=0,finished=0;std::atomic<bool> escape=false;
    std::array<uint64_t,2> answer{};
    std::jthread watchdog([&](std::stop_token token){
        auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(2);
        while(!token.stop_requested()&&entered<2&&std::chrono::steady_clock::now()<deadline)std::this_thread::yield();
        if(entered<2&&!token.stop_requested())escape=true;
    });
    auto work=[&](int,std::span<const GraphAccess> b){
        Id id=b[1].version.object;
        if(id<=2){
            ++entered;
            while(entered<2&&!escape)std::this_thread::yield();
        }
        volatile uint64_t bound=4096;
        uint64_t s=0;for(uint64_t i=1;i<=bound;++i)s+=i;
        auto result=get(b[0].read)+s+id;put(b[1].write,result);
        if(id>2){answer[id-3]=result;++finished;}
    };
    auto s=execute_cpu_graph(req,16*1024*1024,std::span(&input,1),{{1,work}},{},GraphExecution::rolling,retention);
    watchdog.request_stop();
    constexpr uint64_t sum=4096ULL*4097/2;
    need(entered==2&&!escape&&finished==2&&answer[0]==13+2*sum+4&&answer[1]==13+2*sum+6,"two actual retained chains");
    need(s.peak_retained==2&&s.retained_admitted==2&&s.retained_published==2&&s.retained_released==2&&
         s.release_priority_launches==2&&s.peak_charged[Resource::task_slots]==4&&s.proofs==4&&s.retired==5&&s.terminal==Credits{},"retained capacity exact");
    // Release depends on an unrelated later producer. Refuse this before
    // any compute because its credits might be held by the retained chain.
    Dependency dep{2,DependencyKind::computed};tasks[2].semantic.dependencies=std::span(&dep,1);
    std::atomic<unsigned> calls=0;bool rejected=false;
    try{execute_cpu_graph(req,16*1024*1024,std::span(&input,1),{{1,[&](int,std::span<const GraphAccess>){++calls;}}},{},GraphExecution::rolling,retention);}
    catch(const std::logic_error&){rejected=true;}
    need(rejected&&!calls,"future release prerequisite denied");
    tasks[2].semantic.dependencies={};
    // Retained output cannot be shared with a second consumer.
    a[3][0].data={1,1,1};rejected=false;
    try{execute_cpu_graph(req,16*1024*1024,std::span(&input,1),{{1,[&](int,std::span<const GraphAccess>){++calls;}}},{},GraphExecution::rolling,retention);}
    catch(const std::logic_error&){rejected=true;}
    need(rejected&&!calls,"retained fanout denied");
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"actual_concurrent_producers\":2,\"actual_releases\":2,\"proofs\":4,\"retired\":5,\"peak_task_slots\":4,\"peak_retained\":2,\"oracle_exact\":true,\"future_release_prerequisite_rejected\":true,\"retained_fanout_rejected\":true,\"terminal_credits_zero\":true,\"swap_quiet\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

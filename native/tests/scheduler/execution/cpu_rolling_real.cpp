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
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
uint64_t load(std::span<const std::byte> b){uint64_t x;need(b.size()==8,"read shape");std::memcpy(&x,b.data(),8);return x;}
void store(std::span<std::byte> b,uint64_t x){need(b.size()==8,"write shape");std::memcpy(b.data(),&x,8);}
void run(ResourceProfile p,GraphExecution mode){
    // Two independent chains. A's output remains live across windows,
    // so B's later task can use a disjoint range while A is blocked.
    // Later aliases must wait for their actual earlier consumers.
    constexpr size_t count=8;
    std::array<Id,1> loc{1};
    uint64_t seed=17;
    std::vector<PlanData> data{{{1,100,1},8,loc,true}};
    std::array<std::array<DataAccess,2>,count> acc{};
    std::vector<PlanTask> tasks;
    PlanStorage storage{1,Location::host,5*8};
    PlanDevice dev{1,DeviceKind::cpu,1,2};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Variant v{{1,1,1,1,DeviceKind::cpu,1,1,false,false,false,c},{100000,CostKind::conservative}};
    for(size_t i=0;i<count;++i){
        Id id=i+1,parent=i<2?100:id-2;
        data.push_back({{1,id,1},8,{},true});
        acc[i]={DataAccess{{1,parent,1},0,8,false},DataAccess{{1,id,1},0,8,true}};
        tasks.push_back({{id,1,1+i%2,1+i/2,{},acc[i],1},1,std::span(&v,1),{1000,CostKind::conservative}});
    }
    PlanRequest req{p,1,std::span(&dev,1),std::span(&storage,1),data,{},tasks,{}};
    req.limits.epoch_tasks=2;
    GraphInput input{{1,100,1},std::as_bytes(std::span(&seed,1))};
    std::atomic<bool> release=false,entered=false,first_finished=false,timeout=false;
    std::jthread watchdog([&](std::stop_token t){
        auto until=std::chrono::steady_clock::now()+std::chrono::milliseconds(500);
        while(!t.stop_requested()&&!release&&std::chrono::steady_clock::now()<until)
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        if(!release&&!t.stop_requested()){timeout=true;release=true;}
    });
    bool later_before_first=false;
    std::array<Id,2> last{};
    auto handler=[&](int,std::span<const GraphAccess> a){
        Id id=a[1].version.object;
        if(id==1){entered=true;while(!release.load())std::this_thread::yield();}
        volatile uint64_t bound=4096;uint64_t sum=0;
        for(uint64_t i=1;i<=bound;++i)sum+=i;
        store(a[1].write,load(a[0].read)+sum+id);
        if(id==1)first_finished=true;
    };
    auto commit=[&](Id id,std::span<const GraphAccess> a){
        auto lane=(id-1)%2,k=(id+1)/2;
        need(last[lane]+(last[lane]?2:lane+1)==id,"same-domain order");last[lane]=id;
        constexpr uint64_t sum=4096ULL*4097/2;
        need(load(a[1].read)==seed+k*sum+k*(lane+k),"independent oracle");
        if(id==4){
            later_before_first=entered&&!first_finished&&!timeout;
            release=true;
        }
    };
    auto s=execute_cpu_graph(req,16*1024*1024,std::span(&input,1),{{1,handler}},commit,mode);
    watchdog.request_stop();
    need(s.computed==count&&s.committed==count&&s.proofs==16&&s.retired==9&&s.epochs==4&&s.terminal==Credits{},"terminal");
    need(s.arena_bytes<=storage.bytes&&s.reused_bytes>0&&s.early_retirements>0,"arena and early retire");
    if(mode==GraphExecution::rolling)need(later_before_first&&!timeout&&s.cross_epoch_launches>0&&s.alias_edges>0,"rolling progress before blocked prior epoch");
    else need(!later_before_first&&timeout&&!s.cross_epoch_launches,"control barrier");
    // An actual fault in one chain must not publish that result or
    // admit descendants of the failed producer. Other independent work
    // already admitted before fault observation need not be rolled back.
    if(mode==GraphExecution::rolling){
        std::atomic<unsigned> active=0,descendants=0;unsigned bad_commit=0;
        bool failed=false;
        try{execute_cpu_graph(req,16*1024*1024,std::span(&input,1),{{1,[&](int,std::span<const GraphAccess> a){
            ++active;struct Guard{std::atomic<unsigned>& a;~Guard(){--a;}} guard{active};
            Id id=a[1].version.object;
            if(id==1)throw std::runtime_error("rolling actual failure");
            if(id%2)++descendants;
            store(a[1].write,load(a[0].read)+id);
        }}},[&](Id id,std::span<const GraphAccess>){if(id%2)++bad_commit;},mode);}
        catch(const std::logic_error&){failed=true;}
        need(failed&&!active&&!descendants&&!bad_commit,"rolling fault quiescence");
    }
    std::cout<<"{\"mode\":\""<<(mode==GraphExecution::rolling?"rolling":"epoch")
      <<"\",\"computed\":"<<s.computed<<",\"committed\":"<<s.committed<<",\"proofs\":"<<s.proofs
      <<",\"retired\":"<<s.retired<<",\"epochs\":"<<s.epochs<<",\"arena_bytes\":"<<s.arena_bytes
      <<",\"alias_edges\":"<<s.alias_edges<<",\"early_retirements\":"<<s.early_retirements
      <<",\"cross_epoch_launches\":"<<s.cross_epoch_launches<<",\"later_commit_before_prior_blocked\":"<<(later_before_first?"true":"false")
      <<",\"watchdog_released\":"<<(timeout?"true":"false")<<",\"oracle_exact\":true,\"terminal_credits_zero\":true}\n";
}
}
int main(){try{
    auto before=discover_host(1);HostPolicy h{};h.reserve_bytes=256*1024*1024;h.allow_smt=true;
    h.ceilings[Resource::host_bytes]=64*1024*1024;h.ceilings[Resource::cpu_lanes]=2;
    h.ceilings[Resource::task_slots]=h.ceilings[Resource::event_slots]=2;
    auto p=admit_host(before,h);
    if(p.cpu_ids.size()!=2){std::cout<<"two_lane_NOT_RUN\n";return 77;}
    run(p,GraphExecution::epoch_barrier);run(p,GraphExecution::rolling);
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

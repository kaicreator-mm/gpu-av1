#include "hetero/cpu_graph.hpp"
#include "hetero/host_profile.hpp"
#include <atomic>
#include <chrono>
#include <cstring>
#include <iostream>
#include <thread>
#include <stdexcept>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
uint64_t get(std::span<const std::byte> b){need(b.size()==8,"read size");uint64_t x;std::memcpy(&x,b.data(),8);return x;}
void put(std::span<std::byte> b,uint64_t x){need(b.size()==8,"write size");std::memcpy(b.data(),&x,8);}
struct Fixture {
    static constexpr unsigned count=24;
    ResourceProfile profile;
    PlanStorage storage{1,Location::host,4096};
    PlanDevice device;
    std::vector<PlanData> data;
    std::vector<std::vector<DataAccess>> acc;
    std::vector<PlanTask> tasks;
    std::array<Id,1> initial_location{1};
    std::array<Variant,1> variants;
    uint64_t input=7;
    std::array<GraphInput,1> inputs;
    Fixture(ResourceProfile p):profile(std::move(p)),device{1,DeviceKind::cpu,1,uint32_t(profile.cpu_ids.size())}{
        Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
        c[Resource::host_bytes]=4096;
        variants[0]={{1,1,1,1,DeviceKind::cpu,1,65536,false,false,false,c},{1000000,CostKind::conservative}};
        data.push_back({{1,100,1},8,initial_location,true});
        inputs[0]={{1,100,1},std::as_bytes(std::span(&input,1))};
        acc.resize(count);
        for(unsigned i=0;i<count;++i){
            Id id=i+1;
            data.push_back({{1,id,1},8,{},true});
            // Two independent roots, then fanout from each, followed by
            // chains. Distinct domains retain same-domain ordered commit.
            Id parent=i<2?100:i<8?Id(1+i%2):Id(i-1);
            acc[i]={{ {1,parent,1},0,8,false},{{1,id,1},0,8,true}};
            tasks.push_back({{id,1,1+i%2,1+i/2,{},acc[i],65536},1,variants,{1000,CostKind::conservative}});
        }
    }
    PlanRequest request(){return {profile,1,std::span(&device,1),std::span(&storage,1),data,{},tasks,{}};}
};
void run(ResourceProfile p,bool gate_test){
    Fixture f(p);std::atomic<bool> gate=false,early=false,stop=false;
    std::vector<Id> commits;
    std::array<uint64_t,Fixture::count+1> expected{};
    constexpr uint64_t sum=65536ULL*65537/2;
    for(unsigned i=0;i<Fixture::count;++i){
        Id id=i+1,parent=f.acc[i][0].data.object;
        expected[id]=(parent==100?7:expected[parent])+sum+id;
    }
    std::jthread watchdog([&](std::stop_token token){
        auto until=std::chrono::steady_clock::now()+std::chrono::seconds(3);
        while(!token.stop_requested()&&!stop&&std::chrono::steady_clock::now()<until)
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        gate=true;
    });
    auto handler=[&](int,std::span<const GraphAccess> a){
        need(a.size()==2&&a[0].write.empty()&&a[1].read.empty(),"access permissions");
        Id id=a[1].version.object;
        if(gate_test&&id==1)while(!gate.load())std::this_thread::yield();
        // Real deterministic integer reduction. Volatile loop seed
        // prevents replacing the entire workload with a constant.
        volatile uint64_t bound=65536;
        uint64_t s=0;for(uint64_t j=1;j<=bound;++j)s+=j;
        put(a[1].write,get(a[0].read)+s+id);
    };
    auto commit=[&](Id id,std::span<const GraphAccess> a){
        need(a[0].write.empty()&&a[1].write.empty()&&get(a[1].read)==expected[id],"independent oracle");
        if(id>2)need(std::find(commits.begin(),commits.end(),id-2)!=commits.end(),"ordered domain");
        if(id==2&&gate_test){early=!gate.load();gate=true;}
        commits.push_back(id);
    };
    auto s=execute_cpu_graph(f.request(),16*1024*1024,f.inputs,{{1,handler}},commit);
    stop=true;watchdog.request_stop();
    need(!gate_test||early,"independent commit blocked by unrelated head");
    need(s.computed==24&&s.committed==24&&s.proofs==48&&s.retired==25&&s.reader_releases==68&&s.terminal==Credits{}&&commits.size()==24,"terminal graph");
    need(s.provider.submitted==24&&s.provider.completed==24&&!s.provider.failed&&s.peak_live<=p.cpu_ids.size(),"physical provider count");
    std::cout<<"{\"workers\":"<<p.cpu_ids.size()<<",\"computed\":"<<s.computed<<",\"committed\":"<<s.committed
      <<",\"proofs\":"<<s.proofs<<",\"retired\":"<<s.retired<<",\"reader_releases\":"<<s.reader_releases
      <<",\"resident_bytes\":"<<s.resident_bytes<<",\"copied_input_bytes\":"<<s.copied_input_bytes
      <<",\"credit_denials\":"<<s.credit_denials<<",\"peak_live\":"<<s.peak_live<<",\"waits\":"<<s.waits
      <<",\"planning_ns\":"<<s.planning_ns<<",\"dispatch_ns\":"<<s.dispatch_ns<<",\"wall_ns\":"<<s.wall_ns
      <<",\"independent_commit_before_head\":"<<(early?"true":"false")<<",\"oracle_exact\":true,\"terminal_credits_zero\":true}\n";
    // Actual worker failure: no failed-result commit and all workers
    // joined before return. Invalid budget is rejected before handler.
    std::atomic<unsigned> active=0,calls=0;
    bool rejected=false;unsigned bad_commits=0;
    try{execute_cpu_graph(f.request(),16*1024*1024,f.inputs,{{1,[&](int,std::span<const GraphAccess> a){
        ++calls;++active;struct Guard{std::atomic<unsigned>& a;~Guard(){--a;}} g{active};
        if(a[1].version.object==1)throw std::runtime_error("actual worker failure");
        std::this_thread::sleep_for(std::chrono::milliseconds(5));put(a[1].write,0);
    }}},[&](Id id,std::span<const GraphAccess>){if(id==1)++bad_commits;});}
    catch(const std::logic_error&){rejected=true;}
    need(rejected&&calls>0&&!active&&!bad_commits,"actual fault quiescence");
    calls=0;rejected=false;auto bad=f.request();bad.profile.admitted[Resource::host_bytes]=16*1024*1024+199;
    try{execute_cpu_graph(bad,16*1024*1024,f.inputs,{{1,[&](int,std::span<const GraphAccess>){++calls;}}},commit);}
    catch(const std::logic_error&){rejected=true;}
    need(rejected&&!calls,"capacity fail before launch");
}
}
int main(){try{
    auto before=discover_host(1);HostPolicy policy{};policy.reserve_bytes=256*1024*1024;
    policy.ceilings[Resource::host_bytes]=64*1024*1024;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=2;
    policy.ceilings[Resource::cpu_lanes]=1;auto p=admit_host(before,policy);
    run(p,false);
    policy.allow_smt=true;policy.ceilings[Resource::cpu_lanes]=2;
    auto q=admit_host(before,policy);
    if(q.cpu_ids.size()==2)run(q,true);else std::cout<<"two_lane_NOT_RUN\n";
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"actual worker failure, budget denial, independent domain/fanout, terminal accounting PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

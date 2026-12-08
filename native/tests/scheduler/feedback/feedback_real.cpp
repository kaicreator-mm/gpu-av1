#include "hetero/feedback.hpp"
#include "hetero/host_profile.hpp"
#include <array>
#include <atomic>
#include <thread>
#include <chrono>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <sys/resource.h>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
constexpr uint64_t items=65536;
uint64_t read(std::span<const std::byte> a){uint64_t x;need(a.size()==8,"input");std::memcpy(&x,a.data(),8);return x;}
void write(std::span<std::byte> a,uint64_t x){need(a.size()==8,"output");std::memcpy(a.data(),&x,8);}
uint64_t kernel(uint64_t seed,bool fast){
    uint64_t sum=0;uint32_t mul=1,add=0;
    volatile unsigned rounds=64;
    if(fast)for(unsigned r=0;r<rounds;++r){mul*=1664525U;add=add*1664525U+1013904223U;}
    for(uint64_t j=0;j<items;++j){
        uint32_t x=uint32_t(seed+j*2654435761ULL);
        if(fast)x=mul*x+add;
        else for(unsigned r=0;r<rounds;++r)x=x*1664525U+1013904223U;
        sum+=uint64_t(x^(x>>13));
    }
    return sum;
}
uint64_t reference(uint64_t seed){
    uint64_t sum=0;
    for(uint64_t j=0;j<items;++j){
        uint64_t x=(seed+j*2654435761ULL)&0xffffffffULL;
        for(unsigned r=0;r<64;++r)x=(x*1664525ULL+1013904223ULL)&0xffffffffULL;
        sum+=x^(x/8192);
    }
    return sum;
}
struct Fixture{
    static constexpr unsigned count=24;
    ResourceProfile profile;
    PlanDevice device;
    PlanStorage storage{1,Location::host,8192};
    std::array<Id,1> loc{1};
    std::array<Variant,2> variants;
    std::vector<PlanData> data;
    std::array<std::array<DataAccess,2>,count> acc{};
    std::vector<PlanTask> tasks;
    std::array<uint64_t,count+1> oracle{};
    uint64_t input=7;
    std::array<GraphInput,1> inputs;
    Fixture(ResourceProfile p):profile(std::move(p)),device{1,DeviceKind::cpu,1,uint32_t(profile.cpu_ids.size())}{
        Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=4096;
        for(unsigned i=0;i<2;++i)variants[i]={{1,i+1,1,1,DeviceKind::cpu,items,items,false,false,false,c},{i?220000ULL:200000ULL,CostKind::conservative}};
        data.push_back({{1,100,1},8,loc,true});inputs[0]={{1,100,1},std::as_bytes(std::span(&input,1))};
        // Four actual data chains. Later tasks read outputs of earlier
        // tasks; same graph evaluated with S04 and adaptive composition.
        for(unsigned i=0;i<count;++i){
            Id id=i+1,parent=id<=4?100:id-4;
            data.push_back({{1,id,1},8,{},true});
            acc[i]={DataAccess{{1,parent,1},0,8,false},DataAccess{{1,id,1},0,8,true}};
            tasks.push_back({{id,1,0,0,{},acc[i],items},1,variants,{}});
            oracle[id]=reference((parent==100?input:oracle[parent])+id);
        }
    }
    PlanRequest request(){return {profile,1,std::span(&device,1),std::span(&storage,1),data,{},tasks,{}};}
    std::vector<GraphImplementation> implementations(){
        std::vector<GraphImplementation> out;
        for(unsigned i=1;i<=2;++i)out.push_back({i,[i](int,std::span<const GraphAccess> a){
            auto id=a[1].version.object;write(a[1].write,kernel(read(a[0].read)+id,i==2));
        }});
        return out;
    }
};
}
int main(int argc,char** argv){try{
    need(argc==2,"workers argument");unsigned n=std::stoul(argv[1]);need(n==1||n==2,"worker bound");
    auto before=discover_host(1);HostPolicy hp{};hp.allow_smt=n==2;hp.reserve_bytes=256*1024*1024;
    hp.ceilings[Resource::cpu_lanes]=hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=n;
    hp.ceilings[Resource::host_bytes]=64*1024*1024;
    auto p=admit_host(before,hp);
    if(p.cpu_ids.size()!=n){std::cout<<"NOT_RUN worker admission\n";return 77;}
    Fixture f(p);
    // Actual accepted S04 baseline: seed planner, same graph and oracle
    // checked inside worker before any publication.
    auto base_impl=f.implementations();
    for(auto& impl:base_impl){auto run=impl.run;impl.run=[&f,run](int lane,std::span<const GraphAccess> a){
        run(lane,a);need(read(a[1].write)==f.oracle.at(a[1].version.object),"S04 numeric");
    };}
    auto baseline=execute_cpu_graph(f.request(),16*1024*1024,f.inputs,std::move(base_impl),{},GraphExecution::rolling);
    need(baseline.computed==f.count&&baseline.proofs==f.count&&baseline.terminal==Credits{},"S04 baseline");
    std::array<bool,Fixture::count+1> consumed{};
    auto result=[&](Id id,std::span<const GraphAccess> a){
        need(!consumed[id]&&a[1].write.empty()&&read(a[1].read)==f.oracle.at(id),"adaptive numeric");
        if(id>4)need(consumed[id-4],"actual predecessor published");
        consumed[id]=true;
    };
    std::atomic<bool> release_second=false;
    auto adaptive_impl=f.implementations();
    for(auto& impl:adaptive_impl){auto run=impl.run;impl.run=[&,run](int lane,std::span<const GraphAccess> a){
        if(n==2&&a[1].version.object==2){
            auto end=std::chrono::steady_clock::now()+std::chrono::seconds(3);
            while(!release_second&&std::chrono::steady_clock::now()<end)std::this_thread::yield();
            need(release_second,"controlled live worker timeout");
        }
        run(lane,a);
    };}
    auto adaptive=execute_feedback_cpu(f.request(),16*1024*1024,f.inputs,std::move(adaptive_impl),result,[&](uint64_t done,unsigned cap){
        if(n==2&&done>=1&&done<4){release_second=true;return 1u;}
        if(n==2&&done>=4)return 2u;
        return cap;
    });
    need(adaptive.computed==f.count&&adaptive.proofs==f.count&&adaptive.retired==f.count&&adaptive.reader_releases==f.count-4&&adaptive.terminal==Credits{},"actual retirement");
    need(adaptive.implementation_runs.at(1)>=6&&adaptive.implementation_runs.at(2)>0&&adaptive.updates>0&&adaptive.replans<=f.count*2,"actual future route change");
    need(adaptive.trace.size()==f.count,"proof trace coverage");
    std::array<bool,Fixture::count+1> traced{};
    for(auto t:adaptive.trace){
        need(t.task&&t.task<=f.count&&!traced[t.task]&&t.plan_generation&&t.plan_generation<=adaptive.plan_generation&&t.cost_version&&t.cost_version<=adaptive.cost_version&&t.lanes>=1&&t.lanes<=n&&t.elapsed_ns,"proof-bound trace identity");
        traced[t.task]=true;
        if(t.implementation==2)need(t.cost_version>1,"new route requires published cost");
    }
    need(adaptive.cap_changes==(n==2?2:0)&&adaptive.provider.peak_active==n&&adaptive.provider.failed==0,"bounded admission");
    if(n==2)need(adaptive.live_at_change==adaptive.preserved&&adaptive.preserved>0,"live work preservation");
    // Failure after a true proof must prevent descendant publication.
    unsigned final=0;bool failed=false;
    try{execute_feedback_cpu(f.request(),16*1024*1024,f.inputs,f.implementations(),[&](Id,std::span<const GraphAccess>){
        ++final;throw std::logic_error("injected owner failure");});}
    catch(const std::logic_error& e){failed=std::string(e.what())=="injected owner failure";}
    need(failed&&final==1,"failure containment");
    FeedbackBook noise;FeedbackKey key{1,1,1,items,n};noise.seed(key,{200000,CostKind::conservative});
    for(unsigned w=0;w<12;++w)for(unsigned k=0;k<3;++k)need(!noise.observe(key,w%2?100000:300000),"alternating windows");
    need(noise.version()==1,"no thrashing");
    for(unsigned k=0;k<5;++k)need(!noise.observe(key,300000),"confirmation");
    need(noise.observe(key,300000)&&noise.estimate(key,{}).ns==250000,"bounded adjustment");
    auto after=discover_host(2);need(swap_quiet(before,after),"swap quiet");
    rusage u{};need(!getrusage(RUSAGE_SELF,&u)&&uint64_t(u.ru_maxrss)*1024<=p.admitted[Resource::host_bytes],"observed RSS");
    for(auto t:adaptive.trace)std::cout<<"trace task="<<t.task<<" impl="<<t.implementation<<" plan="<<t.plan_generation<<" cost="<<t.cost_version<<" lanes="<<t.lanes<<" elapsed_ns="<<t.elapsed_ns<<'\n';
    std::cout<<"{\"workers\":"<<n<<",\"physical_cores\":"<<p.physical_cores<<",\"computed\":"<<adaptive.computed<<",\"proofs\":"<<adaptive.proofs
        <<",\"retired\":"<<adaptive.retired<<",\"reader_releases\":"<<adaptive.reader_releases<<",\"slow\":"<<adaptive.implementation_runs.at(1)<<",\"fast\":"<<adaptive.implementation_runs.at(2)
        <<",\"updates\":"<<adaptive.updates<<",\"cost_version\":"<<adaptive.cost_version<<",\"replans\":"<<adaptive.replans<<",\"planning_ns\":"<<adaptive.planning_ns
        <<",\"baseline_wall_ns\":"<<baseline.wall_ns<<",\"adaptive_wall_ns\":"<<adaptive.wall_ns<<",\"cap_changes\":"<<adaptive.cap_changes<<",\"live_preserved\":"<<adaptive.preserved
        <<",\"peak_active\":"<<adaptive.peak_active<<",\"rss_bytes\":"<<uint64_t(u.ru_maxrss)*1024
        <<",\"fault_contained\":true,\"noise_contract\":true,\"exact\":true,\"terminal_zero\":true,\"swap_quiet\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

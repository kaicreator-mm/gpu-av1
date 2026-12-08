#include "hetero/device_feedback.hpp"
#include "hetero/host_profile.hpp"
#include <array>
#include <cstring>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
constexpr Id count=8;
constexpr DataVersion input{1,100,1};
uint64_t calc(uint64_t seed,bool fast){
    uint64_t sum=0;uint32_t m=1,a=0;volatile unsigned rounds=64;
    if(fast)for(unsigned r=0;r<rounds;++r){m*=1664525U;a=a*1664525U+1013904223U;}
    for(uint64_t j=0;j<65536;++j){
        uint32_t x=uint32_t(seed+j*2654435761ULL);
        if(fast)x=m*x+a;else for(unsigned r=0;r<rounds;++r)x=x*1664525U+1013904223U;
        sum+=x^(x>>13);
    }return sum;
}
uint64_t reference(uint64_t seed){
    uint64_t sum=0;for(uint64_t j=0;j<65536;++j){
        uint64_t x=(seed+j*2654435761ULL)&0xffffffffULL;
        for(unsigned r=0;r<64;++r)x=(x*1664525ULL+1013904223ULL)&0xffffffffULL;
        sum+=x^(x/8192);
    }return sum;
}
struct Backend final:DevicePlanBackend{
    Credits a{},b{},kept{},release_charge{};
    std::unique_ptr<CpuProvider> cpu;
    std::array<uint64_t,2> inputs{7,7};
    std::array<bool,2> retired{};
    std::array<uint64_t,count+1> temporary{},output{},expected{};
    std::array<bool,count+1> done{};
    unsigned slow{},fast{},gathers{},finishes{},retirements{};
    bool enabled=true,certified=true,finished=false,aborted=false,fail=false;
    Backend(Credits x,Credits y,bool e=true,bool c=true,bool f=false):a(x),b(y),enabled(e),certified(c),fail(f){
        kept[Resource::task_slots]=1;release_charge=a;
        for(Id i=1;i<=count;++i)expected[i]=reference(7+i);
    }
    DeviceWork describe(const PlanStep& s)override{
        if(s.device==1)return {a,{},{},{}};
        need(s.device==2&&s.implementation==2,"route");
        return {b,kept,release_charge,DataVersion{2,s.task,1}};
    }
    std::optional<DeviceWork> describe_alternative(const PlanStep&,const PlanStep& s)override{
        if(!enabled)return {};
        return describe(s);
    }
    bool can_rebind(const PlanStep&,const PlanStep&)const override{return certified;}
    Credits prepare(const PlanRequest& r,const ExecutionPlan& p)override{
        need(p.resident[Resource::host_bytes]==16,"both actual input copies");
        cpu=std::make_unique<CpuProvider>(r.profile,CpuLimits{1,sizeof(Id),1},std::vector<CpuImplementation>{
            {1,[&](int,std::span<const DataAccess>,std::span<const std::byte> payload){Id id;std::memcpy(&id,payload.data(),sizeof id);output[id]=calc(inputs[0]+id,false);}},
            {2,[&](int,std::span<const DataAccess>,std::span<const std::byte> payload){Id id;std::memcpy(&id,payload.data(),sizeof id);temporary[id]=calc(inputs[1]+id,true);}},
            {3,[&](int,std::span<const DataAccess>,std::span<const std::byte> payload){Id id;std::memcpy(&id,payload.data(),sizeof id);output[id]=temporary[id];}}
        });return p.resident;
    }
    bool available(const PlanStep&)const override{return cpu->available();}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> accesses)override{
        need(!retired[s.device-1],"actual input still resident");
        if(s.device==1)++slow;else ++fast;
        return cpu->submit({s.implementation,op,accesses,std::as_bytes(std::span(&s.task,1))});
    }
    std::unique_ptr<CompletionEvent> release(const PlanStep& s,const Operation& op)override{
        need(s.device==2&&temporary[s.task]==expected[s.task]&&!retired[1],"retained proof and backing");
        ++gathers;return cpu->submit({3,op,{},std::as_bytes(std::span(&s.task,1))});
    }
    void finalize(const PlanStep& s)override{
        need(!done[s.task]&&output[s.task]==expected[s.task],"independent result");
        if(fail&&s.device==2)throw std::logic_error("actual alternate finalize failure");
        done[s.task]=true;++finishes;
    }
    std::optional<uint64_t> cpu_epoch()const override{return cpu->completion_epoch();}
    void wait_cpu(uint64_t e)override{cpu->wait_completion(e);}
    void retire(ReplicaKey k)override{
        need(k.first==input&&!retired.at(k.second-1),"actual input retirement");
        if(enabled)need(finishes==count,"candidate input must survive all potential consumers");
        retired[k.second-1]=true;++retirements;
    }
    void finish()override{need(finishes==count&&retirements==2&&cpu->stats().completed==count+gathers,"actual finish");cpu.reset();finished=true;}
    bool abort()noexcept override{cpu.reset();aborted=true;return true;}
};
}
int main(){try{
    auto before=discover_host(1);HostPolicy hp{};hp.reserve_bytes=256*1024*1024;
    hp.ceilings[Resource::host_bytes]=64*1024*1024;hp.ceilings[Resource::cpu_lanes]=hp.ceilings[Resource::event_slots]=1;hp.ceilings[Resource::task_slots]=2;
    auto p=admit_host(before,hp);need(p.cpu_ids.size()==1&&p.admitted[Resource::task_slots]>=2,"admitted resources");
    Credits a{};a[Resource::cpu_lanes]=a[Resource::task_slots]=a[Resource::event_slots]=1;auto b=a;b[Resource::task_slots]=2;
    std::array<PlanDevice,2> devices{{{1,DeviceKind::cpu,1,1},{2,DeviceKind::cpu,2,1}}};
    std::array<PlanStorage,2> stores{{{1,Location::host,8},{2,Location::host,8}}};std::array<Id,2> loc{1,2};
    PlanData data{input,8,loc,true};DataAccess access{input,0,8,false};
    std::array<Variant,2> variants{{{{1,1,1,1,DeviceKind::cpu,65536,65536,false,false,false,a},{200000,CostKind::conservative}},
                                  {{1,2,1,2,DeviceKind::cpu,65536,65536,false,false,false,b},{205000,CostKind::conservative}}}};
    std::vector<PlanTask> tasks;
    for(Id id=1;id<=count;++id)tasks.push_back({{id,1,0,0,{},std::span(&access,1),65536},1,variants,{}});
    PlanRequest req{p,1,devices,stores,std::span(&data,1),{},tasks,{}};
    auto plan=generate_plan(req);need(plan.status==PlanStatus::ok&&plan.steps.size()==count,"initial plan");
    for(auto s:plan.steps)need(s.device==1,"initial fixed route");
    DeviceFeedbackSession session(42,req,16*1024*1024,DeviceExecution::epoch_barrier,false,true);
    Backend actual(a,b);auto r=session.execute(42,1,req,actual);
    need(actual.finished&&actual.slow==6&&actual.fast==2&&actual.gathers==2&&r.execution.prepared_alternatives==8&&r.execution.cross_storage_changes==2&&r.execution.proofs==10&&r.execution.retained==2&&r.execution.terminal==Credits{},"actual feedback route and retained charge");
    for(auto o:r.observations)if(o.device==2)need(o.retained&&o.route_cost_version==2,"retained completion cost version");
    // Same candidates, reversed initial route. Explicit policy exercises
    // the reverse transition from retained to ordinary with real proofs.
    variants[0].cost.ns=300000;variants[1].cost.ns=100000;
    Backend reverse(a,b);auto rr=execute_device_plan(req,16*1024*1024,reverse,false,DeviceDispatch::queues,true,DeviceExecution::epoch_barrier,{},
        [](const PlanStep& s,std::span<const Variant>)->std::optional<DeviceRouteChoice>{if(s.task>=7)return DeviceRouteChoice{1,1,2};return {};});
    need(reverse.finished&&reverse.fast==6&&reverse.gathers==6&&reverse.slow==2&&rr.cross_storage_changes==2&&rr.proofs==14&&rr.retained==6,"reverse actual route");
    variants[0].cost.ns=200000;variants[1].cost.ns=205000;
    auto choose=[](const PlanStep&,std::span<const Variant>){return DeviceRouteChoice{2,2,2};};
    Backend denied(a,b,true,false);auto dr=execute_device_plan(req,16*1024*1024,denied,false,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier,{},choose);
    need(denied.finished&&denied.slow==8&&!denied.fast&&dr.route_rejections>=8&&!dr.cross_storage_changes,"uncertified route rejected");
    Backend absent(a,b,false);auto ar=execute_device_plan(req,16*1024*1024,absent,false,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier,{},choose);
    need(absent.finished&&absent.slow==8&&!ar.prepared_alternatives&&!ar.cross_storage_changes,"unprepared route rejected");
    DeviceFeedbackSession rollback(43,req,16*1024*1024,DeviceExecution::epoch_barrier,false,true);
    Backend faulty(a,b,true,true,true);bool failed=false;
    try{rollback.execute(43,1,req,faulty);}catch(const std::logic_error& e){failed=std::string(e.what())=="actual alternate finalize failure";}
    need(failed&&faulty.aborted&&!faulty.finished&&rollback.cost_version()==1&&rollback.costs().empty(),"actual alternate rollback");
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"prepared_alternatives\":"<<r.execution.prepared_alternatives<<",\"forward_switches\":"<<r.execution.cross_storage_changes<<",\"forward_proofs\":"<<r.execution.proofs<<",\"reverse_switches\":"<<rr.cross_storage_changes<<",\"reverse_proofs\":"<<rr.proofs<<",\"retained_forward\":"<<r.execution.retained<<",\"retained_reverse\":"<<rr.retained<<",\"actual_input_copies\":2,\"uncertified_rejected\":true,\"unprepared_rejected\":true,\"failed_cost_rollback\":true,\"exact\":true,\"terminal_zero\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

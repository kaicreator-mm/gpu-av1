#include "hetero/device_plan.hpp"
#include "hetero/cpu_provider.hpp"
#include "hetero/host_profile.hpp"
#include <array>
#include <cstring>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
constexpr DataVersion root{1,1,1},product{1,2,1},tail{1,3,1},held{2,1,1};
struct Backend final:DevicePlanBackend{
    Credits work;
    std::unique_ptr<CpuProvider> cpu;
    uint64_t input=7,output{},internal{},selected{},last{};
    bool selected_ready{},finished{},stopped{};
    unsigned launches{},releases{},retired{};
    DeviceWork describe(const PlanStep& s)override{
        if(s.task==2)return {work,{},work,held};
        return {s.charge,{},{},{}};
    }
    Credits prepare(const PlanRequest& r,const ExecutionPlan& p)override{
        cpu=std::make_unique<CpuProvider>(r.profile,CpuLimits{1,sizeof(Id),2},
            std::vector<CpuImplementation>{{1,[&](int,std::span<const DataAccess>,std::span<const std::byte> b){
                Id i;std::memcpy(&i,b.data(),sizeof i);
                if(i==1){output=input*3;return;}
                if(i==2){internal=output*5;return;}
                if(i==4){selected=internal+11;return;}
                need(i==3&&selected_ready,"actual retained result must be consumed");
                last=output+selected;
            }}});
        need(p.resident[Resource::host_bytes]==24,"physical replica plan");
        return p.resident;
    }
    bool available(const PlanStep&)const override{return cpu->available();}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> a)override{
        ++launches;return cpu->submit({1,op,a,std::as_bytes(std::span(&s.task,1))});
    }
    std::unique_ptr<CompletionEvent> release(const PlanStep& s,const Operation& op)override{
        need(s.task==2&&internal==105,"actual producer result");
        ++releases;Id release=4;
        return cpu->submit({1,op,{},std::as_bytes(std::span(&release,1))});
    }
    void finalize(const PlanStep& s)override{
        if(s.task==2){need(selected==116,"actual consumer proof");selected_ready=true;}
        if(s.task==3)need(last==137,"actual downstream result");
    }
    std::optional<uint64_t> cpu_epoch()const override{return cpu->completion_epoch();}
    void wait_cpu(uint64_t e)override{cpu->wait_completion(e);}
    void retire(ReplicaKey k)override{
        if(k.first==product)need(last==137,"shared graph data kept through actual descendant");
        ++retired;
    }
    void finish()override{need(cpu->stats().completed==4&&retired==3,"physical proof counts");cpu.reset();finished=true;}
    bool abort()noexcept override{cpu.reset();stopped=true;return true;}
};
}
int main(){try{
    auto before=discover_host(1);HostPolicy hp{};hp.reserve_bytes=256*1024*1024;
    hp.ceilings[Resource::host_bytes]=32*1024*1024;
    hp.ceilings[Resource::cpu_lanes]=hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=1;
    auto p=admit_host(before,hp);Backend b;
    b.work[Resource::cpu_lanes]=b.work[Resource::task_slots]=b.work[Resource::event_slots]=1;
    PlanDevice dev{1,DeviceKind::cpu,1,1};PlanStorage store{1,Location::host,1024};Id loc=1;
    std::array<PlanData,3> data{{{root,8,std::span(&loc,1),true},{product,8,{},true},{tail,8,{},true}}};
    std::array<DataAccess,2> a1{{{root,0,8,false},{product,0,8,true}}},a3{{{product,0,8,false},{tail,0,8,true}}};
    DataAccess a2{product,0,8,false};Dependency dep{2,DependencyKind::computed};
    Variant v{{1,1,1,1,DeviceKind::cpu,1,1,false,false,false,b.work},{10000,CostKind::conservative}};
    std::array<PlanTask,3> tasks{{
        {{1,1,0,0,{},a1,1},1,std::span(&v,1),{}},
        {{2,1,0,0,{},std::span(&a2,1),1},1,std::span(&v,1),{}},
        {{3,1,0,0,std::span(&dep,1),a3,1},1,std::span(&v,1),{}}
    }};
    PlanRequest req{p,1,std::span(&dev,1),std::span(&store,1),data,{},tasks,{}};
    std::vector<DeviceObservation> observations;
    auto s=execute_device_plan(req,8*1024*1024,b,false,DeviceDispatch::queues,true,DeviceExecution::epoch_barrier,[&](const DeviceObservation& o){
        need(o.elapsed_ns&&o.operation==1&&o.device_kind==DeviceKind::cpu&&o.kind==StepKind::compute&&o.lanes==1&&o.implementation==1,"actual observation");
        if(o.task==2)need(b.selected_ready&&b.releases==1&&o.retained,"retained final proof observation");
        else need(!o.retained,"ordinary observation");
        observations.push_back(o);
    });
    need(observations.size()==3&&observations[0].task==1&&observations[1].task==2&&observations[2].task==3,"proof telemetry order");
    need(b.finished&&!b.stopped&&b.launches==3&&b.releases==1&&s.computes==3&&s.completed_steps==3&&s.proofs==4&&s.retained==1&&s.retired==3&&s.reader_releases==2&&s.terminal==Credits{},"unified proof counts");
    need(s.trace.size()==3&&s.trace[0].done_ns<=s.trace[1].ready_ns&&s.trace[1].producer_proof_ns<=s.trace[1].release_submit_ns&&s.trace[1].release_submit_ns<=s.trace[1].final_proof_ns&&s.trace[1].done_ns<=s.trace[2].ready_ns,"proof boundaries");
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"observations\":3,\"actual_compute_steps\":3,\"actual_proofs\":4,\"retained\":1,\"replicas_retired\":3,\"reader_releases\":2,\"exact\":true,\"terminal_zero\":true}\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

#include "hetero/mixed_frontier.hpp"
#include "hetero/cpu_provider.hpp"
#include "hetero/host_profile.hpp"
#include <array>
#include <cstring>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
}
int main(){try{
    auto snapshot=discover_host(1);HostPolicy hp{};
    hp.reserve_bytes=256*1024*1024;hp.ceilings[Resource::host_bytes]=32*1024*1024;
    hp.ceilings[Resource::cpu_lanes]=hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=1;
    auto p=admit_host(snapshot,hp);
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    PlanDevice device{1,DeviceKind::cpu,1,1};PlanStorage storage{1,Location::host,1024};
    Variant v{{1,1,1,1,DeviceKind::cpu,1,1,false,false,false,c},{10000,CostKind::conservative}};
    std::array<PlanTask,2> tasks{{{{1,1,0,0,{},{},1},1,std::span(&v,1),{}},{{2,1,0,0,{},{},1},1,std::span(&v,1),{}}}};
    PlanRequest req{p,1,std::span(&device,1),std::span(&storage,1),{},{},tasks,{}};
    std::array<uint64_t,2> results{};unsigned launches=0,finalizes=0;
    CpuProvider cpu(p,{1,sizeof(Id),1},{{1,[&](int,std::span<const DataAccess>,std::span<const std::byte> payload){
        Id id;std::memcpy(&id,payload.data(),sizeof id);need(id&&id<=2,"id");
        uint64_t r=0;for(uint64_t i=1;i<=1000;i++)r+=i*id;results[id-1]=r;
    }}});
    auto resolver=[&](const PlanStep& s)->MixedWork{
        need(s.device==1&&s.implementation==1,"route");
        auto id=s.task;
        return {id,c,{},{},{},[&]{return cpu.available();},[&,id](const Operation& op){
            ++launches;return cpu.submit({1,op,{},std::as_bytes(std::span(&id,1))});
        },{},[&,id]{need(results[id-1]==id*500500,"actual result before finalization");++finalizes;}};
    };
    auto rejected=[&](const PlanRequest& r,MixedResolver f){
        bool fail=false;try{execute_planned_frontier(r,std::move(f),false);}catch(const std::logic_error&){fail=true;}
        need(fail&&!launches&&!finalizes,"reject before launch");
    };
    rejected(req,[&](const PlanStep& s){auto w=resolver(s);w.work[Resource::host_bytes]=1;return w;});
    rejected(req,[&](const PlanStep& s){auto w=resolver(s);++w.id;return w;});
    auto bad=req;bad.limits.epoch_tasks=1;rejected(bad,resolver);
    Dependency d{1,DependencyKind::committed};tasks[1].semantic.dependencies=std::span(&d,1);rejected(req,resolver);tasks[1].semantic.dependencies={};
    tasks[1].semantic.commit_domain=1;rejected(req,resolver);tasks[1].semantic.commit_domain=0;
    DataAccess a{{1,1,1},0,8,true};tasks[1].semantic.accesses=std::span(&a,1);rejected(req,resolver);tasks[1].semantic.accesses={};
    PlanLink link{1,2,3,1000,1000,CostKind::conservative};bad=req;bad.links=std::span(&link,1);rejected(bad,resolver);
    d.kind=DependencyKind::computed;tasks[1].semantic.dependencies=std::span(&d,1);
    PlannedFrontierOptions options;options.trace=true;
    options.cpu_epoch=[&]{return cpu.completion_epoch();};options.wait_cpu=[&](uint64_t e){cpu.wait_completion(e);};
    auto s=execute_planned_frontier(req,[&](const PlanStep& step){
        auto w=resolver(step);auto launch=w.launch;
        if(step.task==2)w.launch=[&,launch](const Operation& op){need(finalizes==1,"actual parent finalized");return launch(op);};
        return w;
    },false,options);
    need(s.dependency_edges==1&&s.trace.size()==2&&s.trace[0].done_ns<=s.trace[1].ready_ns,"proof-gated dependency");
    need(s.cpu_tasks==2&&!s.cuda_tasks&&launches==2&&finalizes==2&&s.execution.proofs==2&&s.execution.terminal==Credits{},"actual planned proof");
    // One actual retained producer and consumer, followed by its dependent.
    // Equal planner max(work, kept+release) charge; separate operations.
    auto retained=[&](const PlanStep& step){
        auto w=resolver(step);
        if(step.task==1){
            w.retained=DataVersion{2,1,1};w.release=c;
            w.consume=[&](const Operation& op){
                need(results[0]==500500,"actual retained producer");
                Id id=1;++launches;return cpu.submit({1,op,{},std::as_bytes(std::span(&id,1))});
            };
        }else{
            auto launch=w.launch;w.launch=[&,launch](const Operation& op){need(finalizes==1&&launches==2,"retained release before dependent");return launch(op);};
        }
        return w;
    };
    launches=finalizes=0;results={};
    auto held=execute_planned_frontier(req,retained,false,options);
    need(held.execution.proofs==3&&held.execution.retired==1&&held.execution.terminal==Credits{}&&finalizes==2&&launches==3,"actual retained chain");
    need(held.trace[0].producer_proof_ns<=held.trace[0].release_submit_ns&&held.trace[0].release_submit_ns<=held.trace[0].final_proof_ns&&held.trace[0].done_ns<=held.trace[1].ready_ns,"retained proof ordering");
    for(bool release_fault:{false,true})for(bool certified:{false,true}){
        launches=finalizes=0;results={};unsigned aborts=0;auto fail_options=options;
        fail_options.abort_provider=[&]{++aborts;need(cpu.available(),"quiesced worker");return certified;};
        bool failed=false;
        try{execute_planned_frontier(req,[&](const PlanStep& step){
            auto w=retained(step);
            if(step.task==1){
                if(release_fault)w.finalize=[&]{need(results[0]==500500,"actual consumed result");throw std::logic_error("injected finalization failure");};
                else w.consume=[&](const Operation&)->std::unique_ptr<CompletionEvent>{need(results[0]==500500,"actual producer result");throw std::logic_error("injected retained failure");};
            }
            return w;
        },false,fail_options);}catch(const std::exception& e){
            failed=std::string(e.what())==(certified?(release_fault?"injected finalization failure":"injected retained failure"):"composite backend abort not certified");
        }
        need(failed&&aborts==1&&launches==(release_fault?2:1)&&!finalizes&&!results[1],"fault must deny downstream publication");
    }
    std::cout<<"planned composite actual CPU dependency, retained chain, four abort cases and seven prelaunch rejects PASS\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

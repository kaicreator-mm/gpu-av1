#include "hetero/mixed_frontier.hpp"
#include <algorithm>
#include <exception>
#include <chrono>
#include <list>
#include <set>
#include <stdexcept>
#include <thread>
namespace hetero {
namespace {
using Clock=std::chrono::steady_clock;
uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
void need(bool b,const char* msg){if(!b)throw std::logic_error(msg);}
struct Live {
    const MixedWork* work;
    Operation producer,consumer;
    std::unique_ptr<VersionLifetime> life;
    std::optional<Ticket> ticket;
    std::unique_ptr<CompletionEvent> event;
    bool releasing{};
};
}
namespace {
MixedStats execute_bound(Credits caps,std::span<const MixedWork> work,bool serialized,
        const ExecutionPlan* plan,const std::map<Id,PlanDevice>& devices,
        const PlannedFrontierOptions& options,PlannedFrontierStats* out){
    need(caps.valid()&&!work.empty()&&work.size()<=4096,"frontier capacity");
    std::set<Id> ids;std::set<DataVersion> versions;
    for(auto& w:work){
        need(w.id&&w.id<UINT64_MAX/2&&ids.insert(w.id).second&&w.available&&w.launch&&w.work.valid()&&
             w.work[Resource::task_slots]&&w.work[Resource::event_slots],"work descriptor");
        need(bool(w.retained)==bool(w.consume),"retained consumer identity");
        if(w.retained){
            auto v=*w.retained;
            need(v.session&&v.object&&v.version&&versions.insert(v).second&&w.kept.valid()&&w.release.valid()&&
                 w.release[Resource::task_slots]&&w.release[Resource::event_slots],"retained descriptor");
        }else need(w.kept==Credits{}&&w.release==Credits{},"ordinary retained credits");
        for(size_t k=0;k<caps.v.size();k++)
            need(w.work.v[k]<=caps.v[k]&&w.kept.v[k]<=w.work.v[k]&&w.release.v[k]<=caps.v[k]-w.kept.v[k],"release envelope");
    }
    need(bool(options.cpu_epoch)==bool(options.wait_cpu),"CPU notification pair");
    std::map<Id,size_t> indices;
    std::vector<size_t> degree(work.size());
    std::vector<std::vector<size_t>> users(work.size());
    std::map<Id,uint64_t> lanes;
    for(size_t i=0;i<work.size();++i){
        indices.emplace(work[i].id,i);
        if(plan){
            auto& step=plan->steps.at(i);
            need(step.task==work[i].id&&devices.contains(step.device),"bound plan identity");
            for(auto p:step.predecessors){need(p<i,"composite ancestry");++degree[i];users[p].push_back(i);++out->dependency_edges;}
        }
    }
    if(out&&options.trace)out->trace.resize(work.size());
    CreditLedger ledger(caps);std::list<Live> live;
    std::vector<bool> admitted(work.size());MixedStats stats;auto start=Clock::now();
    auto stamp=[&]{return ns(start)+1;};
    if(out&&options.trace)for(size_t i=0;i<work.size();++i){
        auto& t=out->trace[i];auto& s=plan->steps[i];
        t.task=s.task;t.device=s.device;t.implementation=s.implementation;
        if(!degree[i])t.ready_ns=stamp();
    }
    auto trace=[&](size_t i)->CompositeTrace*{return out&&options.trace?&out->trace[i]:nullptr;};
    auto peak=[&]{
        stats.peak_active=std::max<uint64_t>(stats.peak_active,live.size());
        for(size_t k=0;k<caps.v.size();k++)stats.peak.v[k]=std::max(stats.peak.v[k],ledger.used().v[k]);
    };
    try{
        while(stats.completed<work.size()){
            bool progress=false;
            uint64_t epoch=options.cpu_epoch?options.cpu_epoch():0;
            for(auto it=live.begin();it!=live.end();){
                auto& x=*it;auto i=indices.at(x.work->id);auto* t=trace(i);++stats.polls;
                auto state=x.event->poll();need(state!=EventStatus::failed,"physical operation failure");
                if(state!=EventStatus::complete){++it;continue;}
                auto proof=x.event->proof();need(bool(proof),"missing actual proof");++stats.proofs;
                if(t&&!x.releasing)t->producer_proof_ns=stamp();
                if(x.life&&!x.releasing){
                    need(proof->matches(x.producer),"producer proof");
                    x.life->publish(*proof);x.life->commit();ledger.complete(*x.ticket,*proof);
                    x.event.reset();x.life->acquire(x.consumer);x.life->seal();
                    ledger.begin_release(*x.ticket,*x.life,x.consumer);
                    x.releasing=true;if(t)t->release_submit_ns=stamp();x.event=x.work->consume(x.consumer);
                    need(bool(x.event),"missing release event");peak();++it;
                }else{
                    need(proof->matches(x.releasing?x.consumer:x.producer),"final result proof identity");
                    if(t)t->final_proof_ns=stamp();
                    if(x.work->finalize)x.work->finalize();
                    if(x.life){
                        need(proof->matches(x.consumer),"release proof");
                        x.life->release(x.consumer,*proof);
                        ledger.finish_release(*x.ticket,*proof,*x.life);++stats.retired;
                    }else ledger.complete(*x.ticket,*proof);
                    if(plan){
                        auto& step=plan->steps[i];auto& d=devices.at(step.device);
                        auto charge=d.kind==DeviceKind::cpu?step.charge[Resource::cpu_lanes]:1;
                        need(lanes[step.device]>=charge,"device lane accounting");lanes[step.device]-=charge;
                    }
                    if(t)t->done_ns=stamp();
                    for(auto j:users[i]){need(degree[j],"dependency underflow");if(!--degree[j])if(auto* next=trace(j))next->ready_ns=stamp();}
                    ++stats.completed;it=live.erase(it);
                }
                progress=true;
            }
            for(size_t i=0;i<work.size()&&(!serialized||live.empty());i++){
                if(admitted[i]||degree[i])continue;
                uint64_t lane_charge=0;Id device=0;
                if(plan){
                    auto& step=plan->steps[i];device=step.device;auto& d=devices.at(device);
                    lane_charge=d.kind==DeviceKind::cpu?step.charge[Resource::cpu_lanes]:1;
                    if(lane_charge>d.lanes-lanes[device]){++stats.denials;continue;}
                }
                auto& w=work[i];
                if(!w.available()){++stats.denials;continue;}
                auto p=ledger.operation(2*w.id),c=ledger.operation(2*w.id+1);
                live.push_back({&w,p,c,{},{},{},false});auto& x=live.back();
                if(w.retained){
                    x.life=std::make_unique<VersionLifetime>(*w.retained,p);
                    x.ticket=ledger.admit_retained(w.work,w.kept,w.release,*x.life);
                }else x.ticket=ledger.admit(w.work,p);
                if(!x.ticket){live.pop_back();++stats.denials;continue;}
                if(auto* t=trace(i))t->admit_ns=stamp();
                x.event=w.launch(p);need(bool(x.event),"missing launch event");
                if(plan)lanes[device]+=lane_charge;
                admitted[i]=true;++stats.admitted;peak();progress=true;
            }
            if(!progress){
                need(!live.empty(),"no progress with pending frontier");
                auto t=Clock::now();
                bool only_cpu=plan&&std::all_of(live.begin(),live.end(),[&](const Live& x){
                    return devices.at(plan->steps[indices.at(x.work->id)].device).kind==DeviceKind::cpu;
                });
                if(options.cpu_epoch&&only_cpu){options.wait_cpu(epoch);++out->cpu_waits;}
                else std::this_thread::sleep_for(std::chrono::microseconds(10));
                stats.wait_ns+=ns(t);
            }
        }
        need(live.empty()&&!ledger.live()&&ledger.used()==Credits{},"terminal credits");
        stats.terminal=ledger.used();stats.wall_ns=ns(start);return stats;
    }catch(...){
        bool stopped=true;
        for(auto& x:live)if(x.event)stopped=x.event->quiesce()&&stopped;
        for(auto& x:live){if(x.ticket)ledger.quarantine(*x.ticket);if(x.life)x.life->quarantine();}
        if(options.abort_provider){try{stopped=options.abort_provider()&&stopped;}catch(...){stopped=false;}}
        if(!stopped)std::throw_with_nested(std::runtime_error("composite backend abort not certified"));
        throw;
    }
}
}
MixedStats execute_mixed_frontier(Credits caps,std::span<const MixedWork> work,bool serialized){
    return execute_bound(caps,work,serialized,nullptr,{}, {},nullptr);
}
PlannedFrontierStats execute_planned_frontier(const PlanRequest& req,MixedResolver resolve,bool serialized,PlannedFrontierOptions options){
    need(bool(resolve)&&!req.limits.epoch_tasks&&req.links.empty(),"composite frontier profile");
    for(auto& t:req.tasks){
        need(!t.semantic.commit_domain,"composite commit unsupported");
        for(auto d:t.semantic.dependencies)need(d.kind!=DependencyKind::committed,"composite commit dependency unsupported");
        for(auto a:t.semantic.accesses)need(!a.write,"composite output must be consumed inside capability");
    }
    auto start=Clock::now();auto plan=generate_plan(req);PlannedFrontierStats out;
    out.planning_ns=ns(start);
    need(plan.status==PlanStatus::ok&&plan.epochs.size()==1&&plan.steps.size()==req.tasks.size(),"no legal composite plan");
    out.estimated_ns=plan.estimated_ns;out.resident=plan.resident;
    auto caps=req.profile.admitted;
    for(size_t k=0;k<caps.v.size();k++){
        need(plan.resident.v[k]<=caps.v[k],"resident capacity");caps.v[k]-=plan.resident.v[k];
    }
    need(caps.valid(),"transient capacity");
    std::map<Id,PlanDevice> device;
    for(auto& d:req.devices)device.emplace(d.id,d);
    std::set<Id> tasks;
    std::vector<MixedWork> work;
    work.reserve(plan.steps.size());
    for(auto& s:plan.steps){
        need(s.kind==StepKind::compute&&tasks.insert(s.task).second,"unsupported composite step");
        auto w=resolve(s);
        need(w.id==s.task,"resolved task identity");
        for(size_t k=0;k<caps.v.size();k++){
            need(w.release.v[k]<=UINT64_MAX-w.kept.v[k],"release overflow");
            need(s.charge.v[k]==std::max(w.work.v[k],w.kept.v[k]+w.release.v[k]),"planned charge mismatch");
        }
        auto kind=device.at(s.device).kind;
        need(kind==DeviceKind::cpu||kind==DeviceKind::cuda,"composite device");
        if(kind==DeviceKind::cpu)++out.cpu_tasks;else{need(bool(options.abort_provider),"CUDA composite requires explicit abort authority");++out.cuda_tasks;}
        out.route.push_back(s.device);work.push_back(std::move(w));
    }
    out.execution=execute_bound(caps,work,serialized,&plan,device,options,&out);
    return out;
}
}

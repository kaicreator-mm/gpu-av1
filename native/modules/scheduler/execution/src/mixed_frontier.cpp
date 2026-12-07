#include "hetero/mixed_frontier.hpp"
#include <algorithm>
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
MixedStats execute_mixed_frontier(Credits caps,std::span<const MixedWork> work,bool serialized){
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
    CreditLedger ledger(caps);std::list<Live> live;
    std::vector<bool> admitted(work.size());MixedStats stats;auto start=Clock::now();
    auto peak=[&]{
        stats.peak_active=std::max<uint64_t>(stats.peak_active,live.size());
        for(size_t k=0;k<caps.v.size();k++)stats.peak.v[k]=std::max(stats.peak.v[k],ledger.used().v[k]);
    };
    try{
        while(stats.completed<work.size()){
            bool progress=false;
            for(auto it=live.begin();it!=live.end();){
                auto& x=*it;++stats.polls;
                auto state=x.event->poll();need(state!=EventStatus::failed,"physical operation failure");
                if(state!=EventStatus::complete){++it;continue;}
                auto proof=x.event->proof();need(bool(proof),"missing actual proof");++stats.proofs;
                if(x.life&&!x.releasing){
                    need(proof->matches(x.producer),"producer proof");
                    x.life->publish(*proof);x.life->commit();ledger.complete(*x.ticket,*proof);
                    x.event.reset();x.life->acquire(x.consumer);x.life->seal();
                    ledger.begin_release(*x.ticket,*x.life,x.consumer);
                    x.releasing=true;x.event=x.work->consume(x.consumer);
                    need(bool(x.event),"missing release event");peak();++it;
                }else{
                    need(proof->matches(x.releasing?x.consumer:x.producer),"final result proof identity");
                    if(x.work->finalize)x.work->finalize();
                    if(x.life){
                        need(proof->matches(x.consumer),"release proof");
                        x.life->release(x.consumer,*proof);
                        ledger.finish_release(*x.ticket,*proof,*x.life);++stats.retired;
                    }else ledger.complete(*x.ticket,*proof);
                    ++stats.completed;it=live.erase(it);
                }
                progress=true;
            }
            for(size_t i=0;i<work.size()&&(!serialized||live.empty());i++){
                if(admitted[i])continue;
                auto& w=work[i];
                if(!w.available()){++stats.denials;continue;}
                auto p=ledger.operation(2*w.id),c=ledger.operation(2*w.id+1);
                live.push_back({&w,p,c,{},{},{},false});auto& x=live.back();
                if(w.retained){
                    x.life=std::make_unique<VersionLifetime>(*w.retained,p);
                    x.ticket=ledger.admit_retained(w.work,w.kept,w.release,*x.life);
                }else x.ticket=ledger.admit(w.work,p);
                if(!x.ticket){live.pop_back();++stats.denials;continue;}
                x.event=w.launch(p);need(bool(x.event),"missing launch event");
                admitted[i]=true;++stats.admitted;peak();progress=true;
            }
            if(!progress){
                need(!live.empty(),"no progress with pending frontier");
                auto t=Clock::now();std::this_thread::sleep_for(std::chrono::microseconds(10));stats.wait_ns+=ns(t);
            }
        }
        need(live.empty()&&!ledger.live()&&ledger.used()==Credits{},"terminal credits");
        stats.terminal=ledger.used();stats.wall_ns=ns(start);return stats;
    }catch(...){
        for(auto& x:live)if(x.event)x.event->quiesce();
        for(auto& x:live)if(x.ticket)ledger.quarantine(*x.ticket);
        throw;
    }
}
PlannedFrontierStats execute_planned_frontier(const PlanRequest& req,MixedResolver resolve,bool serialized){
    need(bool(resolve)&&!req.limits.epoch_tasks&&req.links.empty(),"composite frontier profile");
    for(auto& t:req.tasks){
        need(t.semantic.dependencies.empty()&&!t.semantic.commit_domain,"composite dependency unsupported");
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
    std::map<Id,DeviceKind> device;
    for(auto& d:req.devices)device.emplace(d.id,d.kind);
    std::set<Id> tasks;
    std::vector<MixedWork> work;
    work.reserve(plan.steps.size());
    for(auto& s:plan.steps){
        need(s.kind==StepKind::compute&&s.predecessors.empty()&&tasks.insert(s.task).second,"unsupported composite step");
        auto w=resolve(s);
        need(w.id==s.task,"resolved task identity");
        for(size_t k=0;k<caps.v.size();k++){
            need(w.release.v[k]<=UINT64_MAX-w.kept.v[k],"release overflow");
            need(s.charge.v[k]==std::max(w.work.v[k],w.kept.v[k]+w.release.v[k]),"planned charge mismatch");
        }
        auto kind=device.at(s.device);
        need(kind==DeviceKind::cpu||kind==DeviceKind::cuda,"composite device");
        if(kind==DeviceKind::cpu)++out.cpu_tasks;else ++out.cuda_tasks;
        out.route.push_back(s.device);work.push_back(std::move(w));
    }
    out.execution=execute_mixed_frontier(caps,work,serialized);
    return out;
}
}

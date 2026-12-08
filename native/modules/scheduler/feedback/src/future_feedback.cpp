#include "hetero/future_feedback.hpp"
#include <algorithm>
#include <stdexcept>
#include <set>
namespace hetero {
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
bool policy_ok(const FuturePolicy& p,const FutureInput& in){
    if(!p.pressure||!p.cost_version||p.epoch_tasks>in.limits.tasks||
       p.queries.size()>4096||p.copies.size()>4096||p.commit_queries.size()>4096||
       p.records.size()>4096||p.fallback.size()>4096)return false;
    auto match=[&](const auto& a){return std::all_of(a.begin(),a.end(),[&](const auto& x){
        return x.query.key.pressure==p.pressure;});};
    return match(p.queries)&&match(p.copies)&&match(p.commit_queries);
}
PhysicalResult lower(const SemanticGraph& g,const HardwareProfileView& hw,const FutureInput& in,const FuturePolicy& p){
    auto limits=in.limits;limits.epoch_tasks=p.epoch_tasks;
    return lower_baseline_with_commits(g,hw,in.variants,in.replicas,p.queries,p.copies,
        in.commits,p.commit_queries,p.records,p.fallback,limits,in.control_bytes);
}
// ceil(base * percentage / 100), without overflow.
uint64_t threshold(uint64_t base,unsigned percent){
    return (base/100)*percent+((base%100)*percent+99)/100;
}
}
FutureFeedbackSession::FutureFeedbackSession(size_t budget,unsigned hysteresis):remaining_(budget),hysteresis_(hysteresis){
    need(budget<=16&&hysteresis>0&&hysteresis<=100,"future policy bounds");
}
FutureReceipt FutureFeedbackSession::execute(Id window,const SemanticGraph& g,const HardwareProfileView& hw,
    const FutureInput& in,const FuturePolicy& baseline,const std::optional<FuturePolicy>& candidate,FutureBackend factory){
    need(!busy_&&window>last_window_&&baseline.cost_version>=last_cost_version_&&
        policy_ok(baseline,in)&&baseline.epoch_tasks==in.limits.epoch_tasks&&bool(factory),"future scope/window");
    need(!candidate||(policy_ok(*candidate,in)&&candidate->cost_version>=baseline.cost_version&&
        candidate->cost_version>=last_cost_version_&&candidate->pressure!=baseline.pressure&&
        candidate->epoch_tasks!=baseline.epoch_tasks),"future candidate scope");
    busy_=true;last_window_=window;
    struct Guard{bool& b;~Guard(){b=false;}} guard{busy_};
    auto current=lower(g,hw,in,baseline);
    need(current.status==PhysicalStatus::valid&&current.request,"no legal future baseline");
    FutureReceipt out;out.window=window;out.cost_version=baseline.cost_version;out.pressure=baseline.pressure;
    out.epoch_tasks=baseline.epoch_tasks;out.baseline_ns=current.plan.estimated_ns;
    if(candidate){
        if(!remaining_)out.decision=FutureDecision::budget;
        else{
            --remaining_; // consume even if rejected or execution fails
            auto next=lower(g,hw,in,*candidate);
            if(next.status!=PhysicalStatus::valid||!next.request)out.decision=FutureDecision::unknown_candidate;
            else{
                out.candidate_ns=next.plan.estimated_ns;
                if(out.candidate_ns<out.baseline_ns&&out.baseline_ns-out.candidate_ns>=threshold(out.baseline_ns,hysteresis_)){
                    current=std::move(next);out.decision=FutureDecision::improved;
                    out.cost_version=candidate->cost_version;out.pressure=candidate->pressure;out.epoch_tasks=candidate->epoch_tasks;
                }else out.decision=FutureDecision::hysteresis;
            }
        }
    }
    auto backend=factory(current);need(bool(backend),"future backend missing");
    const auto owner=current.request;
    out.observations.reserve(current.plan.steps.size());
    // E01 exact checked entry; no route selector. Retain the request owner.
    out.execution=execute_device_plan_checked(owner->execution_view(),owner->control_bytes(),current.plan,*backend,
        false,DeviceDispatch::queues,true,DeviceExecution::rolling,[&](const DeviceObservation& o){
            need(out.observations.size()<current.plan.steps.size(),"future observation bound");
            out.observations.push_back(o);
        });
    need(out.execution.terminal==Credits{}&&out.execution.completed_steps==current.plan.steps.size()&&
        out.observations.size()==current.plan.steps.size(),"incomplete future execution");
    std::set<size_t> seen;
    for(const auto& o:out.observations){
        need(o.step<current.plan.steps.size()&&seen.insert(o.step).second&&o.elapsed_ns,"future observation identity");
        const auto& s=current.plan.steps[o.step];
        need(o.kind==s.kind&&o.task==s.task&&o.device==s.device&&o.implementation==s.implementation&&
            o.from==s.from&&o.to==s.to,"future observation route");
    }
    last_cost_version_=out.cost_version;
    return out;
}
}

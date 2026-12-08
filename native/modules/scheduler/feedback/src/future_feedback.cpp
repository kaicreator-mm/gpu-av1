#include "hetero/future_feedback.hpp"
#include <algorithm>
#include <stdexcept>
#include <set>
#include <chrono>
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
    need(!poisoned_,"future session poisoned");
    need(!busy_&&window>last_window_&&baseline.cost_version>=last_cost_version_&&
        policy_ok(baseline,in)&&baseline.epoch_tasks==in.limits.epoch_tasks&&bool(factory),"future scope/window");
    need(!candidate||(policy_ok(*candidate,in)&&candidate->cost_version>=baseline.cost_version&&
        candidate->cost_version>=last_cost_version_&&candidate->pressure!=baseline.pressure&&
        candidate->epoch_tasks!=baseline.epoch_tasks),"future candidate scope");
    busy_=true;last_window_=window;
    struct Guard{bool& b;~Guard(){b=false;}} guard{busy_};
    using Clock=std::chrono::steady_clock;
    auto elapsed=[](Clock::time_point begin){return uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-begin).count());};
    auto selection_start=Clock::now();
    auto current=lower(g,hw,in,baseline);
    need(current.status==PhysicalStatus::valid&&current.request,"no legal future baseline");
    FutureReceipt out;out.window=window;out.cost_version=baseline.cost_version;out.pressure=baseline.pressure;
    out.epoch_tasks=baseline.epoch_tasks;out.baseline_ns=current.plan.estimated_ns;
    out.plan_attempts=1;out.control_reserved_bytes=in.control_bytes;
    if(candidate){
        if(!remaining_)out.decision=FutureDecision::budget;
        else{
            --remaining_; // consume even if rejected or execution fails
            ++out.plan_attempts;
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
    out.selection_ns=elapsed(selection_start);
    auto binding_start=Clock::now();
    const auto& selected=out.decision==FutureDecision::improved?*candidate:baseline;
    // Bind every selected step to exactly one source cost query. This
    // runs before creating a backend and never grants admission.
    std::vector<CostQuery> bound;bound.reserve(current.plan.steps.size());
    for(const auto& step:current.plan.steps){
        const CostQuery* match=nullptr;
        auto take=[&](const CostQuery& q){need(!match,"ambiguous selected observation query");match=&q;};
        if(step.kind==StepKind::compute){
            for(const auto& q:selected.queries)if(q.task==step.task&&q.query.key.device==step.device&&q.query.key.implementation==step.implementation)take(q.query);
        }else if(step.kind==StepKind::commit){
            for(const auto& q:selected.commit_queries)if(q.task==step.task)take(q.query);
        }else{
            Id link=0;
            for(const auto& tr:current.transfers)if(tr.selected&&tr.from==step.from&&tr.to==step.to&&tr.engine==step.device&&tr.bytes==step.bytes){
                need(!link,"ambiguous selected transfer link");link=tr.link;
            }
            need(link,"missing selected transfer link");
            for(const auto& q:selected.copies)if(q.link==link&&q.bytes==step.bytes)take(q.query);
        }
        need(match&&match->key.pressure==out.pressure,"missing selected observation scope");bound.push_back(*match);
    }
    out.binding_ns=elapsed(binding_start);
    // Latch BEFORE invoking the factory, which may itself throw after
    // acquiring resources. Clear only after successful terminal proof,
    // receipt verification and backend destruction. Never infer safety
    // from an exception string or a backend abort result alone.
    poisoned_=true;
    auto backend=factory(current);need(bool(backend),"future backend missing");
    const auto owner=current.request;
    out.observations.reserve(current.plan.steps.size());
    // E01 exact checked entry; no route selector. Retain the request owner.
    out.execution=execute_device_plan_checked(owner->execution_view(),owner->control_bytes(),current.plan,*backend,
        false,DeviceDispatch::queues,true,DeviceExecution::rolling,[&](const DeviceObservation& o){
            need(out.observations.size()<current.plan.steps.size(),"future observation bound");
            out.observations.push_back(o);
        });
    auto verification_start=Clock::now();
    need(out.execution.terminal==Credits{}&&out.execution.completed_steps==current.plan.steps.size()&&
        out.observations.size()==current.plan.steps.size(),"incomplete future execution");
    std::set<size_t> seen;
    for(const auto& o:out.observations){
        need(o.step<current.plan.steps.size()&&seen.insert(o.step).second&&o.elapsed_ns,"future observation identity");
        const auto& s=current.plan.steps[o.step];
        need(o.kind==s.kind&&o.task==s.task&&o.device==s.device&&o.implementation==s.implementation&&
            o.from==s.from&&o.to==s.to&&o.bytes==s.bytes&&!o.retained&&!o.route_cost_version,"future observation route");
        out.scoped.push_back({bound[o.step],o.step,o.elapsed_ns});
    }
    out.verification_ns=elapsed(verification_start);
    backend.reset();
    last_cost_version_=out.cost_version;
    poisoned_=false;
    return out;
}
std::vector<ConservativeCost> propose_experimental_costs(const FutureReceipt& receipt,const FuturePolicy& target,Id policy){
    if(!policy||!receipt.window||receipt.pressure!=target.pressure||receipt.epoch_tasks!=target.epoch_tasks||
       receipt.cost_version>=target.cost_version||receipt.execution.terminal!=Credits{}||
       receipt.scoped.size()!=receipt.execution.completed_steps||receipt.scoped.empty()||
       receipt.scoped.size()>1024||receipt.observations.size()!=receipt.scoped.size()||
       receipt.execution.proofs!=receipt.scoped.size()||receipt.execution.route_changes||
       target.queries.size()>4096||target.copies.size()>4096||target.commit_queries.size()>4096||
       target.records.size()>4096||target.fallback.size()>4096)return {};
    auto same=[](const CostQuery& a,const CostQuery& b){
        return a.key==b.key&&a.snapshot==b.snapshot&&a.qualification==b.qualification&&
            a.calibration_dataset==b.calibration_dataset&&a.window_kind==b.window_kind;
    };
    // Verify the complete observation bijection, including records that
    // will not contribute to a proposal. Public receipts are diagnostic,
    // not authenticated qualification documents.
    std::vector<const DeviceObservation*> events(receipt.scoped.size());
    for(const auto& o:receipt.observations){
        if(o.step>=events.size()||events[o.step]||!o.elapsed_ns||o.retained||o.route_cost_version)return {};
        events[o.step]=&o;
    }
    std::set<size_t> all_steps;
    for(const auto& o:receipt.scoped){
        if(o.step>=events.size()||!events[o.step]||!all_steps.insert(o.step).second||
           o.elapsed_ns!=events[o.step]->elapsed_ns||o.query.key.pressure!=receipt.pressure)return {};
        const auto& event=*events[o.step];
        if(o.query.key.device!=event.device)return {};
        if(event.kind==StepKind::compute&&o.query.key.implementation!=event.implementation)return {};
        if(event.kind==StepKind::transfer&&o.query.key.bytes!=event.bytes)return {};
    }
    // Only an explicit existing conservative scope may be refreshed.
    // No new unobserved route, no replacement of qualified evidence.
    std::vector<ConservativeCost> out;
    for(const auto& old:target.fallback){
        const CostQuery* q=nullptr;bool ambiguous=false;
        auto consider=[&](const auto& xs){for(const auto& x:xs)if(x.query.key==old.key&&x.query.snapshot==old.snapshot&&x.query.window_kind==old.window_kind){
            if(q&&!same(*q,x.query))ambiguous=true;
            else q=&x.query;
        }};
        consider(target.queries);consider(target.copies);consider(target.commit_queries);
        if(!q||ambiguous||q->key.pressure!=receipt.pressure||
           resolve_cost(*q,target.records,target.fallback).status!=CostResolution::conservative)continue;
        uint64_t peak=0;size_t samples=0;std::set<size_t> seen;
        for(const auto& o:receipt.scoped)if(same(o.query,*q)){
            if(o.step>=receipt.scoped.size()||!seen.insert(o.step).second||!o.elapsed_ns)return {};
            peak=std::max(peak,o.elapsed_ns);++samples;
        }
        if(samples<2||peak>UINT64_MAX/2)continue;
        out.push_back({old.key,old.snapshot,policy,old.window_kind,peak*2});
    }
    return out;
}
}

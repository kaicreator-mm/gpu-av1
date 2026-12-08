#include "hetero/cost_model.hpp"
#include <limits>
namespace hetero {
namespace {
constexpr size_t max_records=4096;
bool known_window(CostWindowKind k)noexcept{
    switch(k){case CostWindowKind::route_service:case CostWindowKind::transfer_event:
    case CostWindowKind::transfer_host:case CostWindowKind::owner_cpu:
    case CostWindowKind::whole_graph:return true;}
    return false;
}
bool applicable_window(CostSubject subject,CostWindowKind k)noexcept{
    switch(subject){
    case CostSubject::compute:return k==CostWindowKind::route_service;
    case CostSubject::transfer:return k==CostWindowKind::transfer_event||k==CostWindowKind::transfer_host;
    case CostSubject::control:return k==CostWindowKind::owner_cpu;
    case CostSubject::contention:return k==CostWindowKind::route_service||k==CostWindowKind::whole_graph;
    }
    return false;
}
bool valid_record(const ScopedCostRecord& r) noexcept{
    const auto& e=r.evidence;
    return r.currentness==CostCurrentness::qualified&&r.qualification&&r.snapshot&&r.dataset&&
        known_window(r.window_kind)&&applicable_window(e.scope.subject,r.window_kind)&&
        match_measured_evidence(e.scope,e)==EvidenceMatch::exact_scope&&e.samples>=2&&
        e.uncertainty_ns&&*e.uncertainty_ns<e.duration_ns&&
        *e.uncertainty_ns<=std::numeric_limits<uint64_t>::max()-e.duration_ns;
}
}
ResolvedCost resolve_cost(const CostQuery& q,std::span<const ScopedCostRecord> records,
                         std::span<const ConservativeCost> fallback) noexcept{
    using S=CostResolution;
    auto result=[](S s){ResolvedCost r;r.status=s;return r;};
    if(!q.key.complete()||!q.snapshot||!q.qualification||!q.calibration_dataset||
       !known_window(q.window_kind)||!applicable_window(q.key.subject,q.window_kind)||
       records.size()>max_records||fallback.size()>max_records)return result(S::invalid);
    const ScopedCostRecord* match=nullptr;
    for(const auto& r:records){
        if(r.evidence.scope!=q.key||r.snapshot!=q.snapshot||r.qualification!=q.qualification||
           r.dataset!=q.calibration_dataset||r.window_kind!=q.window_kind||
           r.use!=CostUse::calibration||r.currentness!=CostCurrentness::qualified)continue;
        if(!valid_record(r))return result(S::invalid);
        if(match)return result(S::ambiguous);
        match=&r;
    }
    if(match){
        const auto& e=match->evidence;auto u=*e.uncertainty_ns;
        return {S::measured,{e.duration_ns+u,CostKind::measured},e.receipt,e.window,0,
            e.duration_ns,e.duration_ns-u,e.duration_ns+u,e.samples};
    }
    const ConservativeCost* policy=nullptr;
    for(const auto& f:fallback)if(f.key==q.key&&f.snapshot==q.snapshot&&f.window_kind==q.window_kind){
        if(!f.policy||!f.upper_ns)return result(S::invalid);
        if(policy)return result(S::ambiguous);
        policy=&f;
    }
    if(policy)return {S::conservative,{policy->upper_ns,CostKind::conservative},0,0,policy->policy,
        0,0,policy->upper_ns,0};
    return result(S::unknown);
}
namespace {
bool current_profile(const CostQuery& q,const HardwareProfileView& hw) noexcept{
    return valid_hardware_profile(hw)&&q.key.hardware==hw.hardware_identity&&q.snapshot==hw.admission.snapshot;
}
ResolvedCost unavailable() noexcept{return {};}
}
ResolvedCost resolve_compute_cost(const CostQuery& q,const HardwareProfileView& hw,
    const TaskDeclaration& task,const Capability& cap,std::span<const RegisteredVariant> variants,
    std::span<const ScopedCostRecord> records,std::span<const ConservativeCost> fallback) noexcept{
    const auto& k=q.key;
    if(!current_profile(q,hw)||k.subject!=CostSubject::compute||
       q.window_kind!=CostWindowKind::route_service||
       k.operation!=task.semantic.operation||k.equivalence!=task.equivalence||
       k.implementation!=cap.implementation||k.device!=cap.device||
       k.work_units!=task.semantic.work_items||
       admit_variant(hw,task,cap,variants)!=VariantAdmission::eligible)return unavailable();
    return resolve_cost(q,records,fallback);
}
ResolvedCost resolve_transfer_cost(const CostQuery& q,const HardwareProfileView& hw,
    Id link,uint64_t bytes,std::span<const ScopedCostRecord> records,
    std::span<const ConservativeCost> fallback) noexcept{
    const auto& k=q.key;
    if(!current_profile(q,hw)||k.subject!=CostSubject::transfer||
       q.window_kind!=CostWindowKind::transfer_host||k.link!=link||k.bytes!=bytes||
       k.work_units!=1||!profile_transfer_eligible(hw,link,bytes))return unavailable();
    for(const auto& l:hw.links)if(l.id==link&&l.engine==k.device)return resolve_cost(q,records,fallback);
    return unavailable();
}
ResolvedCost resolve_context_cost(const CostQuery& q,const HardwareProfileView& hw,
    std::span<const ScopedCostRecord> records,std::span<const ConservativeCost> fallback) noexcept{
    if(!current_profile(q,hw)||(q.key.subject!=CostSubject::control&&q.key.subject!=CostSubject::contention))
        return unavailable();
    auto r=resolve_cost(q,records,fallback);
    r.planner={}; // contextual estimate only, cannot be added as an operation cost
    return r;
}
bool independent_holdout(const ScopedCostRecord& a,const ScopedCostRecord& b) noexcept{
    return valid_record(a)&&valid_record(b)&&a.use==CostUse::calibration&&b.use==CostUse::holdout&&
        a.qualification==b.qualification&&a.snapshot==b.snapshot&&a.dataset!=b.dataset&&
        a.evidence.receipt!=b.evidence.receipt&&a.evidence.window!=b.evidence.window&&
        a.evidence.scope==b.evidence.scope&&a.window_kind==b.window_kind;
}
}

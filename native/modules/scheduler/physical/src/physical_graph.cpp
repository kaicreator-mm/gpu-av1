#include "hetero/physical_graph.hpp"
#include <algorithm>
#include <set>

namespace hetero {
PhysicalResult lower_resident_baseline(const SemanticGraph& g,const HardwareProfileView& hw,
    std::span<const RegisteredVariant> variants,std::span<const InitialReplica> replicas,
    std::span<const RouteCostQuery> queries,std::span<const ScopedCostRecord> records,
    std::span<const ConservativeCost> fallback,PlanLimits limits){
    PhysicalResult out;
    constexpr size_t bound=4096;
    if(g.nodes.size()>128||replicas.size()>bound||queries.size()>bound||
       variants.size()>bound||records.size()>bound||fallback.size()>bound||
       limits.tasks>128||limits.variants_per_task>8||limits.steps>1024||
       limits.attempts>4096||limits.descriptors>4096){
        out.status=PhysicalStatus::bounds;return out;
    }
    if(!valid_hardware_profile(hw))return out;
    auto logical=generate_logical_alternatives(g,hw,variants,{},{},0);
    if(logical.status!=LogicalStatus::valid||!logical.baseline){
        out.status=PhysicalStatus::no_baseline;out.rejected_task=logical.unavailable_task;return out;
    }
    for(const auto& n:g.nodes)if(n.commit_domain){
        out.status=PhysicalStatus::unsupported_commit;out.rejected_task=n.task;return out;
    }
    std::vector<PlanStorage> storage;
    for(const auto& s:hw.storage)if(s.capacity_bytes&&
        (s.location!=Location::device||hw.admission.gpu_admitted))
        storage.push_back({s.id,s.location,*s.capacity_bytes});
    std::vector<PlanDevice> devices;
    for(const auto& d:hw.devices)if(d.provider_registered&&d.lanes&&
        (d.kind==DeviceKind::cpu||(d.kind==DeviceKind::cuda&&hw.admission.gpu_admitted))&&
        std::any_of(storage.begin(),storage.end(),[&](auto s){return s.id==d.storage;})){
        auto lanes=d.kind==DeviceKind::cpu?std::min<uint64_t>(*d.lanes,hw.admission.admitted[Resource::cpu_lanes]):*d.lanes;
        if(lanes)devices.push_back({d.id,d.kind,d.storage,static_cast<uint32_t>(lanes)});
    }
    std::map<DataVersion,std::vector<Id>> locations;
    std::set<std::pair<DataVersion,Id>> seen;
    for(auto r:replicas){
        auto v=std::find_if(g.versions.begin(),g.versions.end(),[&](auto x){return x.id==r.version;});
        if(v==g.versions.end()||v->origin!=VersionOrigin::external||
           std::none_of(storage.begin(),storage.end(),[&](auto s){return s.id==r.storage;})||
           !seen.emplace(r.version,r.storage).second)return out;
        locations[r.version].push_back(r.storage);
    }
    std::vector<PlanData> data;
    for(const auto& v:g.versions){
        auto& loc=locations[v.id];std::sort(loc.begin(),loc.end());
        if(v.origin==VersionOrigin::external&&loc.empty())return out;
        data.push_back({v.id,v.bytes,loc,v.sealed_ephemeral});
    }
    std::map<Id,std::vector<Variant>> costs;
    std::vector<PlanTask> tasks;
    bool missing=false;
    for(const auto& n:g.nodes){
        auto& usable=costs[n.task];
        for(const auto& cap:n.capabilities){
            PhysicalRouteTrace trace{n.task,cap.device,cap.implementation,RouteDecision::ineligible,{},false};
            if(admit_variant(hw,n.declaration(),cap,variants)==VariantAdmission::eligible&&
               std::any_of(devices.begin(),devices.end(),[&](auto d){return d.id==cap.device;})){
                const CostQuery* q=nullptr;bool duplicate=false;
                for(const auto& entry:queries)if(entry.task==n.task&&
                    entry.query.key.device==cap.device&&entry.query.key.implementation==cap.implementation){
                    if(q){duplicate=true;break;}q=&entry.query;
                }
                trace.decision=duplicate?RouteDecision::ambiguous_query:RouteDecision::missing_query;
                if(q&&!duplicate){
                    trace.cost=resolve_compute_cost(*q,hw,n.declaration(),cap,variants,records,fallback);
                    trace.decision=RouteDecision::unresolved;
                    if(trace.cost.planner.ns&&(trace.cost.planner.kind==CostKind::measured||
                         trace.cost.planner.kind==CostKind::conservative)){
                        trace.decision=RouteDecision::usable;
                        usable.push_back({cap,trace.cost.planner});
                    }
                }
            }
            out.routes.push_back(trace);
        }
        if(usable.empty()){
            if(!missing)out.rejected_task=n.task;
            missing=true;
        }
        tasks.push_back({n.declaration().semantic,n.equivalence,usable,{}});
    }
    if(missing){out.status=PhysicalStatus::no_cost;return out;}
    out.plan=generate_plan({hw.admission,0,devices,storage,data,{},tasks,limits});
    if(out.plan.status!=PlanStatus::ok){out.status=PhysicalStatus::planner_rejected;return out;}
    for(auto& tr:out.routes)tr.selected=std::any_of(out.plan.steps.begin(),out.plan.steps.end(),[&](const auto& s){
        return s.kind==StepKind::compute&&s.task==tr.task&&s.device==tr.device&&s.implementation==tr.implementation;
    });
    out.status=PhysicalStatus::valid;return out;
}
}

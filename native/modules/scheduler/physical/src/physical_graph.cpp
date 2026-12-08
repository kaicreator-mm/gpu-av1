#include "hetero/physical_graph.hpp"
#include <algorithm>
#include <set>
#include <tuple>

namespace hetero {
PhysicalRequest::PhysicalRequest(const PlanRequest& r,const ResourceProfile& full,uint64_t control)
    :reduced_(r.profile),full_(full),commit_device_(r.commit_device),control_(control),limits_(r.limits),
     devices_(r.devices.begin(),r.devices.end()),storage_(r.storage.begin(),r.storage.end()),
     links_(r.links.begin(),r.links.end()),locations_(r.data.size()),dependencies_(r.tasks.size()),
     accesses_(r.tasks.size()),variants_(r.tasks.size()){
    data_.reserve(r.data.size());tasks_.reserve(r.tasks.size());
    for(size_t i=0;i<r.data.size();++i){
        auto d=r.data[i];
        locations_[i].assign(d.initial_locations.begin(),d.initial_locations.end());
        d.initial_locations=locations_[i];data_.push_back(d);
    }
    for(size_t i=0;i<r.tasks.size();++i){
        auto t=r.tasks[i];
        dependencies_[i].assign(t.semantic.dependencies.begin(),t.semantic.dependencies.end());
        accesses_[i].assign(t.semantic.accesses.begin(),t.semantic.accesses.end());
        variants_[i].assign(t.variants.begin(),t.variants.end());
        t.semantic.dependencies=dependencies_[i];t.semantic.accesses=accesses_[i];
        t.variants=variants_[i];tasks_.push_back(t);
    }
}
PlanRequest PhysicalRequest::planning_view()const &{
    return {reduced_,commit_device_,devices_,storage_,data_,links_,tasks_,limits_};
}
PlanRequest PhysicalRequest::execution_view()const &{
    return {full_,commit_device_,devices_,storage_,data_,links_,tasks_,limits_};
}
PhysicalResult lower_baseline_with_commits(const SemanticGraph& g,const HardwareProfileView& original_hw,
    std::span<const RegisteredVariant> variants,std::span<const InitialReplica> replicas,
    std::span<const RouteCostQuery> queries,std::span<const TransferCostQuery> copies,
    std::span<const RegisteredCommit> commits,std::span<const CommitCostQuery> commit_queries,
    std::span<const ScopedCostRecord> records,
    std::span<const ConservativeCost> fallback,PlanLimits limits,uint64_t control_bytes){
    PhysicalResult out;
    auto reduced=original_hw.admission;
    if(!valid_hardware_profile(original_hw)||control_bytes>=reduced.admitted[Resource::host_bytes])return out;
    reduced.admitted[Resource::host_bytes]-=control_bytes;
    HardwareProfileView hw{original_hw.hardware_identity,original_hw.discovered_host,reduced,original_hw.devices,original_hw.storage,original_hw.links};
    constexpr size_t bound=4096;
    if(g.nodes.size()>128||replicas.size()>bound||queries.size()>bound||
       variants.size()>bound||records.size()>bound||fallback.size()>bound||copies.size()>bound||commits.size()>128||commit_queries.size()>bound||
       limits.tasks>128||limits.variants_per_task>8||limits.steps>1024||
       limits.attempts>4096||limits.descriptors>4096){
        out.status=PhysicalStatus::bounds;return out;
    }
    if(!valid_hardware_profile(hw))return out;
    auto logical=generate_logical_alternatives(g,hw,variants,{},{},0);
    if(logical.status!=LogicalStatus::valid||!logical.baseline){
        out.status=PhysicalStatus::no_baseline;out.rejected_task=logical.unavailable_task;return out;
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
    std::vector<PlanLink> links;
    // Each direction/engine/extent identifies at most one physical link
    // in the current Planner IR. Reject ambiguous hardware descriptors.
    std::set<std::tuple<Id,Id,Id>> link_ids;
    for(const auto& l:hw.links)if(!link_ids.emplace(l.from,l.to,l.engine).second)return out;
    std::set<uint64_t> extents;
    for(const auto& v:g.versions)extents.insert(v.bytes);
    if(!extents.empty()&&hw.links.size()>bound/extents.size()){
        out.status=PhysicalStatus::bounds;return out;
    }
    for(const auto& l:hw.links)for(auto bytes:extents){
        PhysicalTransferTrace tr{l.id,l.from,l.to,l.engine,bytes,RouteDecision::ineligible,{},false};
        const auto* engine=find_device(hw,l.engine);
        auto available=[&](Id id){return std::any_of(storage.begin(),storage.end(),[&](auto s){return s.id==id;});};
        // Legacy execution seam admits DMA only with GPU admission.
        if(hw.admission.gpu_admitted&&engine&&engine->lanes&&available(l.from)&&available(l.to)&&
            profile_transfer_eligible(hw,l.id,bytes)){
            const CostQuery* q=nullptr;bool duplicate=false;
            for(const auto& entry:copies)if(entry.link==l.id&&entry.bytes==bytes){
                if(q){duplicate=true;break;}q=&entry.query;
            }
            tr.decision=duplicate?RouteDecision::ambiguous_query:RouteDecision::missing_query;
            if(q&&!duplicate){
                tr.cost=resolve_transfer_cost(*q,hw,l.id,bytes,records,fallback);
                tr.decision=RouteDecision::unresolved;
                if(tr.cost.planner.ns&&(tr.cost.planner.kind==CostKind::measured||tr.cost.planner.kind==CostKind::conservative)){
                    tr.decision=RouteDecision::usable;
                    links.push_back({l.from,l.to,l.engine,0,0,tr.cost.planner.kind,bytes,tr.cost.planner.ns});
                    // DMA does not own storage in F02. Planner's legacy
                    // device descriptor needs a valid storage anchor.
                    if(std::none_of(devices.begin(),devices.end(),[&](auto d){return d.id==l.engine;}))
                        devices.push_back({l.engine,DeviceKind::dma,l.from,*engine->lanes});
                }
            }
        }
        out.transfers.push_back(tr);
    }
    std::map<Id,Cost> commit_costs;
    Id commit_device=0;
    Credits commit_charge{};
    commit_charge[Resource::cpu_lanes]=commit_charge[Resource::task_slots]=commit_charge[Resource::event_slots]=1;
    for(const auto& n:g.nodes)if(n.commit_domain){
        PhysicalCommitTrace tr{n.task,n.commit_domain,0,0,RouteDecision::missing_query,{},false};
        const RegisteredCommit* binding=nullptr;bool duplicate=false;
        for(const auto& b:commits)if(b.domain==n.commit_domain){
            if(binding){duplicate=true;break;}binding=&b;
        }
        auto reject=[&](PhysicalStatus status){
            out.commits.push_back(tr);out.status=status;out.rejected_task=n.task;
        };
        if(!binding||duplicate){
            if(duplicate)tr.decision=RouteDecision::ambiguous_query;
            reject(PhysicalStatus::unsupported_commit);return out;
        }
        const auto& cap=binding->capability;tr.device=cap.device;tr.implementation=cap.implementation;
        // Preserve existing planner's commit resource and single owner
        // contract; never silently undercharge a callback.
        if(cap.kind!=DeviceKind::cpu||cap.resources!=commit_charge||
           (commit_device&&commit_device!=cap.device)||
           std::none_of(devices.begin(),devices.end(),[&](auto d){return d.id==cap.device;})){
            tr.decision=RouteDecision::ineligible;reject(PhysicalStatus::unsupported_commit);return out;
        }
        auto semantic=n.declaration().semantic;semantic.operation=cap.operation;
        semantic.commit_domain=0;semantic.sequence=0;
        TaskDeclaration task{semantic,cap.equivalence,std::span(&cap,1)};
        if(admit_variant(hw,task,cap,variants)!=VariantAdmission::eligible){
            tr.decision=RouteDecision::ineligible;reject(PhysicalStatus::unsupported_commit);return out;
        }
        const CostQuery* q=nullptr;duplicate=false;
        for(const auto& entry:commit_queries)if(entry.task==n.task){
            if(q){duplicate=true;break;}q=&entry.query;
        }
        tr.decision=duplicate?RouteDecision::ambiguous_query:RouteDecision::missing_query;
        if(q&&!duplicate){
            tr.cost=resolve_compute_cost(*q,hw,task,cap,variants,records,fallback);
            tr.decision=RouteDecision::unresolved;
            if(tr.cost.planner.ns&&(tr.cost.planner.kind==CostKind::measured||tr.cost.planner.kind==CostKind::conservative)){
                tr.decision=RouteDecision::usable;
                commit_device=cap.device;commit_costs.emplace(n.task,tr.cost.planner);
            }
        }
        if(tr.decision!=RouteDecision::usable){reject(PhysicalStatus::no_cost);return out;}
        out.commits.push_back(tr);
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
        tasks.push_back({n.declaration().semantic,n.equivalence,usable,n.commit_domain?commit_costs.at(n.task):Cost{}});
    }
    if(missing){out.status=PhysicalStatus::no_cost;return out;}
    const PlanRequest request{hw.admission,commit_device,devices,storage,data,links,tasks,limits};
    auto owned=std::make_shared<PhysicalRequest>(request,original_hw.admission,control_bytes);
    out.plan=generate_plan(owned->planning_view());
    if(out.plan.status!=PlanStatus::ok){out.status=PhysicalStatus::planner_rejected;return out;}
    for(auto& tr:out.routes)tr.selected=std::any_of(out.plan.steps.begin(),out.plan.steps.end(),[&](const auto& s){
        return s.kind==StepKind::compute&&s.task==tr.task&&s.device==tr.device&&s.implementation==tr.implementation;
    });
    for(auto& tr:out.transfers)tr.selected=std::any_of(out.plan.steps.begin(),out.plan.steps.end(),[&](const auto& s){
        return s.kind==StepKind::transfer&&s.from==tr.from&&s.to==tr.to&&s.device==tr.engine&&s.bytes==tr.bytes;
    });
    for(auto& tr:out.commits)tr.selected=std::any_of(out.plan.steps.begin(),out.plan.steps.end(),[&](const auto& s){
        return s.kind==StepKind::commit&&s.task==tr.task&&s.device==tr.device;
    });
    out.request=std::move(owned);
    out.status=PhysicalStatus::valid;return out;
}
PhysicalResult lower_baseline(const SemanticGraph& g,const HardwareProfileView& hw,
    std::span<const RegisteredVariant> variants,std::span<const InitialReplica> replicas,
    std::span<const RouteCostQuery> queries,std::span<const TransferCostQuery> copies,
    std::span<const ScopedCostRecord> records,std::span<const ConservativeCost> fallback,PlanLimits limits){
    return lower_baseline_with_commits(g,hw,variants,replicas,queries,copies,{},{},records,fallback,limits);
}
PhysicalResult lower_resident_baseline(const SemanticGraph& g,const HardwareProfileView& hw,
    std::span<const RegisteredVariant> variants,std::span<const InitialReplica> replicas,
    std::span<const RouteCostQuery> queries,std::span<const ScopedCostRecord> records,
    std::span<const ConservativeCost> fallback,PlanLimits limits){
    return lower_baseline(g,hw,variants,replicas,queries,{},records,fallback,limits);
}
}

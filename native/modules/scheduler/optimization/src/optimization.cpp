#include "hetero/optimization.hpp"
#include <array>
#include <algorithm>
#include <set>
namespace hetero {
namespace {
constexpr size_t max_edges=8192,max_nodes=128,max_rules=4096,max_changes=256;
constexpr std::array<RuleDescriptor,9> rules{{
    {OptimizationRule::redundant_publication,true},{OptimizationRule::batch,true},
    {OptimizationRule::chain,true},{OptimizationRule::split,true},
    {OptimizationRule::early_reader,false},{OptimizationRule::reuse,true},
    {OptimizationRule::prefetch,false},{OptimizationRule::critical_path,true},
    {OptimizationRule::wake,false}}};
bool bounded(const SemanticGraph& g,std::span<const RegisteredVariant> v,std::span<const RegisteredGroup> groups){
    if(g.nodes.size()>max_nodes||g.edges.size()>max_edges||g.versions.size()>4096||
       g.aliases.size()>4096||v.size()>max_rules||groups.size()>max_rules)return false;
    size_t descriptors=4096;
    for(const auto& n:g.nodes){
        if(n.capabilities.size()>8)return false;
        for(auto count:{n.capabilities.size(),n.dependencies.size(),n.accesses.size()}){
            if(count>descriptors)return false;
            descriptors-=count;
        }
    }
    size_t members=4096;
    for(const auto& group:groups){
        if(group.exact.members.size()>64||group.exact.members.size()>members)return false;
        members-=group.exact.members.size();
    }
    return true;
}
std::set<Id> protected_targets(std::span<const RegisteredGroup> groups){
    std::set<Id> out;
    for(const auto& x:groups)for(const auto& m:x.exact.members)out.insert(m.task);
    return out;
}
// Validate the full source via the existing identity verifier's eligible
// projection; unavailable routes must remain declared but are not selected.
LogicalAlternatives identity(const SemanticGraph& g,const HardwareProfileView& hw,
    std::span<const RegisteredVariant> variants){
    return generate_logical_alternatives(g,hw,variants,{},{},0);
}
bool valid_cert(const SemanticGraph& g,const EdgeCertificate& c,const std::set<Id>& protected_ids){
    const auto& e=c.removed;const auto& w=c.witness;
    return e.origin==SemanticEdgeOrigin::explicit_dependency&&e.phase==DependencyKind::published&&!e.version&&
        w.origin==SemanticEdgeOrigin::data_publication&&w.phase==DependencyKind::published&&w.version&&
        w.from==e.from&&w.to==e.to&&!protected_ids.contains(e.to)&&
        std::binary_search(g.edges.begin(),g.edges.end(),e)&&std::binary_search(g.edges.begin(),g.edges.end(),w);
}
std::optional<SemanticGraph> rebuild(const SemanticGraph& g,std::span<const EdgeCertificate> cs){
    auto nodes=g.nodes;
    for(const auto& c:cs){
        auto n=std::find_if(nodes.begin(),nodes.end(),[&](const auto& x){return x.task==c.removed.to;});
        if(n==nodes.end())return {};
        auto d=std::find_if(n->dependencies.begin(),n->dependencies.end(),[&](const auto& x){
            return x.task==c.removed.from&&x.kind==DependencyKind::published;});
        if(d==n->dependencies.end())return {};
        n->dependencies.erase(d);
    }
    std::vector<TaskDeclaration> ts;
    for(const auto& n:nodes)ts.push_back(n.declaration());
    auto result=generate_semantic_graph({g.versions,ts,g.aliases});
    return std::move(result.graph);
}
}
std::span<const RuleDescriptor> optimization_registry() noexcept{return rules;}
bool verify_edge_rewrite(const SemanticGraph& g,const EdgeRewrite& x,const HardwareProfileView& hw,
    std::span<const RegisteredVariant> variants,std::span<const RegisteredGroup> groups){
    if(x.status!=EdgeRewriteStatus::valid||!x.candidate||!bounded(g,variants,groups)||
       x.certificates.size()>max_changes||!bounded(*x.candidate,variants,groups))return false;
    if(identity(g,hw,variants).status!=LogicalStatus::valid)return false;
    auto protected_ids=protected_targets(groups);
    std::set<SemanticEdge> removed;
    for(const auto& c:x.certificates)
        if(!valid_cert(g,c,protected_ids)||!removed.insert(c.removed).second)return false;
    auto expected=rebuild(g,x.certificates);
    if(!expected)return false;
    auto a=identity(*expected,hw,variants),b=identity(*x.candidate,hw,variants);
    if(a.status!=LogicalStatus::valid||b.status!=LogicalStatus::valid||!a.baseline||!b.baseline||
       !verify_identity_rewrite(*expected,*b.baseline,hw,variants)||
       !verify_identity_rewrite(*x.candidate,*a.baseline,hw,variants)||
       expected->nodes.size()!=x.candidate->nodes.size())return false;
    // Identity verification permits narrowing eligible routes. This pass
    // must preserve even unavailable declarations exactly.
    for(size_t i=0;i<expected->nodes.size();++i){
        const auto& ac=expected->nodes[i].capabilities;const auto& bc=x.candidate->nodes[i].capabilities;
        if(!std::equal(ac.begin(),ac.end(),bc.begin(),bc.end(),same_capability))return false;
    }
    std::vector<SemanticEdge> edges;
    for(const auto& e:g.edges)if(!removed.contains(e))edges.push_back(e);
    return edges==x.candidate->edges;
}
EdgeRewrite remove_redundant_publications(const SemanticGraph& g,const HardwareProfileView& hw,
    std::span<const RegisteredVariant> variants,std::span<const RegisteredGroup> groups,size_t budget){
    EdgeRewrite out;
    if(!bounded(g,variants,groups)||budget>max_changes){out.status=EdgeRewriteStatus::bounds;return out;}
    if(identity(g,hw,variants).status!=LogicalStatus::valid)return out;
    auto protected_ids=protected_targets(groups);
    // One direct witness per (producer, consumer); no transitive phase
    // inference and no dependency removal based on topological order.
    std::map<std::pair<Id,Id>,SemanticEdge> witnesses;
    for(const auto& e:g.edges)if(e.origin==SemanticEdgeOrigin::data_publication&&e.phase==DependencyKind::published&&e.version)
        witnesses.try_emplace({e.from,e.to},e);
    for(const auto& e:g.edges){
        if(e.origin!=SemanticEdgeOrigin::explicit_dependency||e.phase!=DependencyKind::published)continue;
        auto it=witnesses.find({e.from,e.to});if(it==witnesses.end())continue;
        if(protected_ids.contains(e.to)){++out.protected_edges;continue;}
        if(out.certificates.size()==budget){++out.omitted;continue;}
        out.certificates.push_back({e,it->second});
    }
    out.candidate=rebuild(g,out.certificates);
    out.status=EdgeRewriteStatus::valid;
    if(!verify_edge_rewrite(g,out,hw,variants,groups)){
        out.status=EdgeRewriteStatus::invalid_certificate;out.candidate.reset();
    }
    return out;
}
CriticalPathReport analyze_critical_path(const ExecutionPlan& plan){
    CriticalPathReport out;
    const auto n=plan.steps.size();
    if(plan.status!=PlanStatus::ok||!n||n>4096||!plan.estimated_ns)return out;
    std::vector<uint64_t> duration(n),finish(n),remaining(n);
    std::vector<size_t> parent(n,n);
    size_t edges=0,end=0;
    for(size_t i=0;i<n;++i){
        const auto& step=plan.steps[i];
        if(step.end_ns<=step.start_ns||step.end_ns>plan.estimated_ns||
           step.predecessors.size()>32768-edges)return {};
        edges+=step.predecessors.size();
        duration[i]=step.end_ns-step.start_ns;
        std::set<size_t> seen;
        uint64_t start=0;
        for(auto p:step.predecessors){
            if(p>=i||!seen.insert(p).second||plan.steps[p].end_ns>step.start_ns)return {};
            if(finish[p]>start||(finish[p]==start&&p<parent[i])){start=finish[p];parent[i]=p;}
        }
        if(duration[i]>UINT64_MAX-start)return {};
        finish[i]=start+duration[i];remaining[i]=duration[i];
        if(finish[i]>finish[end])end=i;
    }
    out.dependency_bound_ns=finish[end];out.estimated_ns=plan.estimated_ns;
    if(out.dependency_bound_ns>out.estimated_ns)return {};
    for(size_t i=n;i-->0;)for(auto p:plan.steps[i].predecessors){
        if(remaining[i]>UINT64_MAX-duration[p])return {};
        remaining[p]=std::max(remaining[p],duration[p]+remaining[i]);
    }
    for(size_t i=0;i<n;++i){
        auto prefix=finish[i]-duration[i];
        if(remaining[i]>out.dependency_bound_ns-prefix)return {};
        out.priorities.push_back({i,finish[i],remaining[i],out.dependency_bound_ns-prefix-remaining[i]});
    }
    for(size_t i=end;i<n;i=parent[i])out.critical_steps.push_back(i);
    std::reverse(out.critical_steps.begin(),out.critical_steps.end());
    std::sort(out.priorities.begin(),out.priorities.end(),[](auto a,auto b){
        return a.remaining_ns!=b.remaining_ns?a.remaining_ns>b.remaining_ns:a.step<b.step;
    });
    out.valid=true;return out;
}
OptimizationResult optimize_frontier(const SemanticGraph& g,const HardwareProfileView& hw,const OptimizationInput& in){
    OptimizationResult out;
    if(!bounded(g,in.variants,in.groups)||in.max_groups>64||in.max_removals>max_changes)return out;
    out.registered=select_physical_candidate(g,hw,in.variants,in.groups,in.mappings,in.bindings,in.replicas,
        in.queries,in.group_queries,in.copies,in.commits,in.commit_queries,in.records,in.fallback,in.limits,in.control_bytes,in.max_groups);
    out.baseline_path=analyze_critical_path(out.registered.baseline.plan);
    out.edges=remove_redundant_publications(g,hw,in.variants,in.groups,in.max_removals);
    if(out.edges.status!=EdgeRewriteStatus::valid)return out;
    if(out.edges.certificates.empty()){
        out.edge_disposition=out.edges.protected_edges?RuleDisposition::protected_source:
            out.edges.omitted?RuleDisposition::budget:RuleDisposition::no_change;
        return out;
    }
    out.edge_plan=lower_baseline_with_commits(*out.edges.candidate,hw,in.variants,in.replicas,in.queries,
        in.copies,in.commits,in.commit_queries,in.records,in.fallback,in.limits,in.control_bytes);
    if(out.edge_plan->status!=PhysicalStatus::valid)return out;
    out.edge_path=analyze_critical_path(out.edge_plan->plan);
    out.edge_disposition=RuleDisposition::candidate;
    // Edge elimination is not a measured control-time saving. Keep the
    // existing valid selection on ties, including no-change identity.
    uint64_t best=UINT64_MAX;
    for(const auto& s:out.registered.scores)
        if(out.registered.selected&&s.rule==*out.registered.selected&&s.disposition==CandidateDisposition::valid)
            best=s.estimated_ns;
    out.select_edges=out.edge_plan->plan.estimated_ns<best;
    return out;
}
WindowSearchResult choose_residency_window(const SemanticGraph& g,const HardwareProfileView& hw,
    const OptimizationInput& common,std::span<const WindowCostScope> scopes,
    std::optional<WindowGrowthBudget> growth){
    WindowSearchResult out;
    if(!bounded(g,common.variants,common.groups)||scopes.size()>8){
        out.status=WindowSearchStatus::bounds;return out;
    }
    if(scopes.empty()||scopes.front().epoch_tasks!=common.limits.epoch_tasks)return out;
    std::set<size_t> windows;std::set<Id> pressures;
    for(const auto& x:scopes){
        if(!x.pressure||x.epoch_tasks>common.limits.tasks||
           !windows.insert(x.epoch_tasks).second||!pressures.insert(x.pressure).second)return out;
        if(x.queries.size()>4096||x.copies.size()>4096||x.commit_queries.size()>4096||
           x.records.size()>4096||x.fallback.size()>4096){
            out.status=WindowSearchStatus::bounds;return out;
        }
        auto matched=[&](const auto& xs){return std::all_of(xs.begin(),xs.end(),[&](const auto& q){
            return q.query.key.pressure==x.pressure;});};
        if(!matched(x.queries)||!matched(x.copies)||!matched(x.commit_queries))return out;
    }
    for(const auto& x:scopes){
        WindowCandidate c;c.epoch_tasks=x.epoch_tasks;c.pressure=x.pressure;
        auto limits=common.limits;limits.epoch_tasks=x.epoch_tasks;
        c.physical=lower_baseline_with_commits(g,hw,common.variants,common.replicas,x.queries,x.copies,
            common.commits,x.commit_queries,x.records,x.fallback,limits,common.control_bytes);
        if(c.physical.status==PhysicalStatus::valid){
            for(const auto& step:c.physical.plan.steps)if(step.kind==StepKind::transfer){
                if(step.bytes>UINT64_MAX-c.transfer_bytes){out.status=WindowSearchStatus::invalid;out.selected.reset();return out;}
                c.transfer_bytes+=step.bytes;++c.transfers;
            }
        }
        out.candidates.push_back(std::move(c));
        auto i=out.candidates.size()-1;const auto& current=out.candidates.back().physical;
        if(!i){
            if(current.status!=PhysicalStatus::valid){out.status=WindowSearchStatus::no_baseline;return out;}
            out.selected=0;
        }else if(current.status==PhysicalStatus::valid){
            auto& candidate=out.candidates.back();
            const auto& baseline=out.candidates.front();
            if(growth){
                auto exceeds=[](uint64_t value,uint64_t base,uint64_t allowed){
                    return value>base&&value-base>allowed;
                };
                const auto& a=current.plan.resident;const auto& b=baseline.physical.plan.resident;
                candidate.growth_rejected=exceeds(a[Resource::host_bytes],b[Resource::host_bytes],growth->host_bytes)||
                    exceeds(a[Resource::device_bytes],b[Resource::device_bytes],growth->device_bytes)||
                    exceeds(a[Resource::pinned_bytes],b[Resource::pinned_bytes],growth->pinned_bytes)||
                    exceeds(candidate.transfer_bytes,baseline.transfer_bytes,growth->transfer_bytes)||
                    exceeds(candidate.transfers,baseline.transfers,growth->transfers);
            }
            if(!candidate.growth_rejected&&current.plan.estimated_ns<out.candidates[*out.selected].physical.plan.estimated_ns)
                out.selected=i;
        }
    }
    out.status=WindowSearchStatus::valid;return out;
}
WindowChoice select_window_for_goal(const WindowSearchResult& search,const WindowGoal& goal){
    WindowChoice out;
    if(search.status!=WindowSearchStatus::valid||search.candidates.empty()||
       search.candidates.size()>8||search.candidates.front().physical.status!=PhysicalStatus::valid||
       !search.candidates.front().physical.request)return out;
    switch(goal.objective){
    case WindowObjective::estimated_latency:case WindowObjective::device_residence:
    case WindowObjective::transfer_bytes:case WindowObjective::host_residence:break;
    default:return out;
    }
    uint64_t score=0;
    for(size_t i=0;i<search.candidates.size();++i){
        const auto& c=search.candidates[i];const auto& p=c.physical;
        if(c.growth_rejected||p.status!=PhysicalStatus::valid||!p.request||
           p.plan.status!=PlanStatus::ok||!p.plan.estimated_ns)continue;
        const auto host=p.plan.resident[Resource::host_bytes];
        const auto device=p.plan.resident[Resource::device_bytes];
        if(p.plan.estimated_ns>goal.max_estimated_ns||device>goal.max_device_bytes||
           c.transfer_bytes>goal.max_transfer_bytes||host>goal.max_host_bytes)continue;
        ++out.eligible;
        uint64_t value=p.plan.estimated_ns;
        switch(goal.objective){
        case WindowObjective::estimated_latency:break;
        case WindowObjective::device_residence:value=device;break;
        case WindowObjective::transfer_bytes:value=c.transfer_bytes;break;
        case WindowObjective::host_residence:value=host;break;
        }
        if(!out.index||value<score){out.index=i;score=value;}
    }
    out.status=out.index?WindowChoiceStatus::selected:WindowChoiceStatus::no_match;
    return out;
}
}

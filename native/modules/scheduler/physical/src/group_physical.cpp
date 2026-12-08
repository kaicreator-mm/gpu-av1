#include "hetero/group_physical.hpp"
#include <algorithm>
#include <set>
#include <tuple>
namespace hetero {
GroupPhysicalResult lower_group_candidate(const SemanticGraph& g,const LogicalGroup& candidate,
    const HardwareProfileView& hw,std::span<const RegisteredVariant> variants,
    std::span<const RegisteredGroup> groups,std::span<const GroupImplementation> mappings,
    std::span<const RegisteredGroupRoute> bindings,std::span<const InitialReplica> replicas,
    std::span<const RouteCostQuery> queries,const CostQuery& group_cost,
    std::span<const TransferCostQuery> copies,std::span<const RegisteredCommit> commits,
    std::span<const CommitCostQuery> commit_queries,std::span<const ScopedCostRecord> records,
    std::span<const ConservativeCost> fallback,PlanLimits limits,uint64_t control_bytes){
    GroupPhysicalResult out;out.rule=candidate.rule;
    if(g.nodes.size()>128||candidate.members.size()>64||candidate.outputs.size()>4096||
       bindings.size()>4096||queries.size()>4096||variants.size()>4096)return out;
    if(validate_logical_group(g,candidate,hw,variants,groups,mappings)!=LogicalHandoff::valid)return out;
    if(candidate.envelope.retained!=Credits{}||candidate.envelope.release!=Credits{}){
        out.status=GroupPhysicalStatus::unsupported_envelope;return out;
    }
    const RegisteredGroupRoute* binding=nullptr;
    out.status=GroupPhysicalStatus::invalid_binding;
    for(const auto& b:bindings)if(b.rule==candidate.rule){
        if(binding)return out;
        binding=&b;
    }
    if(!binding||binding->receipt!=candidate.provider_receipt)return out;
    const auto& cap=binding->capability;
    if(cap.implementation!=candidate.implementation||
       cap.device!=candidate.members.front().route.device||cap.kind!=candidate.members.front().route.kind||
       cap.resources!=candidate.charge)return out;
    std::set<Id> members;
    std::set<DataVersion> hidden(candidate.hidden.begin(),candidate.hidden.end());
    uint64_t extent=0;
    for(const auto& m:candidate.members){
        auto n=std::find_if(g.nodes.begin(),g.nodes.end(),[&](const auto& x){return x.task==m.task;});
        if(n==g.nodes.end()||n->commit_domain||n->work_items>UINT64_MAX-extent)return out;
        extent+=n->work_items;members.insert(m.task);
    }
    if(binding->work_items!=extent)return out;
    const Id representative=*members.begin();
    // Preserve all external phase dependencies; inferred data publication
    // is independently rebuilt from canonical whole-version accesses.
    auto mapped=[&](Id id){return members.contains(id)?representative:id;};
    std::vector<SemanticNode> nodes;
    std::vector<DataAccess> accesses;
    std::vector<Dependency> dependencies;
    auto add_access=[&](DataAccess a){
        if(hidden.contains(a.data))return;
        if(std::none_of(accesses.begin(),accesses.end(),[&](auto b){
            return a.data==b.data&&a.offset==b.offset&&a.bytes==b.bytes&&a.write==b.write;
        }))accesses.push_back(a);
    };
    auto add_dep=[](std::vector<Dependency>& deps,Dependency d){
        if(std::none_of(deps.begin(),deps.end(),[&](auto v){return v.task==d.task&&v.kind==d.kind;}))
            deps.push_back(d);
    };
    for(auto n:g.nodes){
        if(members.contains(n.task)){
            for(auto a:n.accesses)add_access(a);
            for(auto d:n.dependencies)if(!members.contains(d.task))add_dep(dependencies,d);
        }else{
            auto original=std::move(n.dependencies);n.dependencies.clear();
            for(auto d:original){d.task=mapped(d.task);add_dep(n.dependencies,d);}
            nodes.push_back(std::move(n));
        }
    }
    // O02 proved that every hidden intermediate is private and every
    // exposed output is fully covered; no partial split publication.
    SemanticNode combined{representative,cap.operation,0,0,cap.equivalence,extent,
        std::move(dependencies),std::move(accesses),{cap}};
    if(admit_variant(hw,combined.declaration(),cap,variants)!=VariantAdmission::eligible)return out;
    nodes.push_back(std::move(combined));
    std::vector<DeclaredVersion> versions;
    for(const auto& v:g.versions)if(!hidden.contains(v.id))versions.push_back(v);
    std::vector<TaskDeclaration> declarations;
    for(const auto& n:nodes)declarations.push_back(n.declaration());
    auto graph=generate_semantic_graph({versions,declarations,g.aliases});
    out.status=GroupPhysicalStatus::invalid_contraction;
    if(!graph.graph)return out;
    // Independently compare every external typed boundary edge after
    // contraction, with duplicate edges collapsed, including data IDs.
    for(auto e:candidate.boundary){
        e.from=mapped(e.from);e.to=mapped(e.to);
        if(std::find(graph.graph->edges.begin(),graph.graph->edges.end(),e)==graph.graph->edges.end())return out;
    }
    std::vector<RouteCostQuery> costs;
    for(const auto& q:queries)if(!members.contains(q.task))costs.push_back(q);
    costs.push_back({representative,group_cost});
    out.physical=lower_baseline_with_commits(*graph.graph,hw,variants,replicas,costs,copies,commits,commit_queries,records,fallback,limits,control_bytes);
    out.status=GroupPhysicalStatus::planning_rejected;
    if(out.physical.status!=PhysicalStatus::valid)return out;
    out.status=GroupPhysicalStatus::valid;out.representative=representative;
    out.members.assign(members.begin(),members.end());out.outputs=candidate.outputs;
    return out;
}
}

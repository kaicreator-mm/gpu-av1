#include "hetero/logical_graph.hpp"
#include <algorithm>

namespace hetero {
LogicalHandoff validate_logical_group(const SemanticGraph& g,const LogicalGroup& group,
    const HardwareProfileView& hw,std::span<const RegisteredVariant> variants,
    std::span<const RegisteredGroup> groups,std::span<const GroupImplementation> impl){
    auto verdict=verify_group(g,group.proposal(),hw,variants,groups);
    if(!verdict)return LogicalHandoff::group;
    if(verify_group_outputs(g,group.proposal(),hw,variants,groups,group.mapping(),impl)!=MappingStatus::valid)
        return LogicalHandoff::mapping;
    if(group.boundary!=verdict.boundary)return LogicalHandoff::derived_boundary;
    if(group.charge!=verdict.charge)return LogicalHandoff::derived_charge;
    return LogicalHandoff::valid;
}
LogicalAlternatives generate_logical_alternatives(const SemanticGraph& g,
    const HardwareProfileView& hw,std::span<const RegisteredVariant> variants,
    std::span<const RegisteredGroup> groups,std::span<const GroupImplementation> impl,
    size_t max_attempts){
    LogicalAlternatives r;
    constexpr size_t max_registry=4096,max_budget=64;
    if(g.nodes.size()>4096||g.versions.size()>4096||g.aliases.size()>4096||
       g.edges.size()>8192||variants.size()>max_registry||groups.size()>max_registry||
       impl.size()>max_registry||max_attempts>max_budget){
        r.status=LogicalStatus::bounds;return r;
    }
    // Bound borrowed descriptor sizes before copying. O02 revalidates the
    // authoritative graph, including edges, aliases and topological order.
    size_t remaining=4096;
    for(const auto& n:g.nodes){
        if(n.capabilities.size()>8){r.status=LogicalStatus::bounds;return r;}
        for(auto count:{n.capabilities.size(),n.accesses.size(),n.dependencies.size()}){
            if(count>remaining){r.status=LogicalStatus::bounds;return r;}
            remaining-=count;
        }
    }
    if(g.topological_order.size()!=g.nodes.size())return r;
    auto baseline=g;
    for(auto& n:baseline.nodes){
        const auto declaration=n.declaration();
        std::vector<Capability> eligible;
        for(const auto& c:n.capabilities)
            if(admit_variant(hw,declaration,c,variants)==VariantAdmission::eligible)
                eligible.push_back(c);
        if(eligible.empty()){
            r.status=LogicalStatus::no_baseline;r.unavailable_task=n.task;return r;
        }
        n.capabilities=std::move(eligible);
    }
    if(!verify_identity_rewrite(g,baseline,hw,variants))return r;
    r.baseline=std::move(baseline);
    r.status=LogicalStatus::valid;
    std::vector<const RegisteredGroup*> ordered;
    ordered.reserve(groups.size());
    for(const auto& group:groups)ordered.push_back(&group);
    std::stable_sort(ordered.begin(),ordered.end(),[](auto a,auto b){return a->rule<b->rule;});
    const auto attempted=std::min(max_attempts,ordered.size());
    r.omitted=ordered.size()-attempted;
    for(size_t i=0;i<attempted;++i){
        const auto& cert=*ordered[i];const auto& p=cert.exact;
        auto verdict=verify_group(g,p,hw,variants,groups);
        if(!verdict||cert.rule!=p.rule){
            r.rejected.push_back({cert.rule,CandidateReject::group,
                cert.rule==p.rule?verdict.status:GroupStatus::registration,MappingStatus::group});
            continue;
        }
        const GroupImplementation* mapping=nullptr;bool ambiguous=false;
        for(const auto& m:impl)if(m.rule==cert.rule){
            if(mapping){ambiguous=true;break;}
            mapping=&m;
        }
        if(!mapping||ambiguous){
            r.rejected.push_back({cert.rule,ambiguous?CandidateReject::ambiguous_implementation:
                CandidateReject::missing_implementation,GroupStatus::valid,MappingStatus::registration});
            continue;
        }
        const auto m=verify_group_outputs(g,p,hw,variants,groups,*mapping,impl);
        if(m!=MappingStatus::valid){
            r.rejected.push_back({cert.rule,CandidateReject::mapping,GroupStatus::valid,m});continue;
        }
        r.alternatives.push_back({cert.rule,cert.provider_receipt,mapping->implementation,p.kind,
            {p.members.begin(),p.members.end()},{p.slices.begin(),p.slices.end()},
            {p.hidden.begin(),p.hidden.end()},p.envelope,verdict.charge,
            std::move(verdict.boundary),{mapping->outputs.begin(),mapping->outputs.end()}});
    }
    return r;
}
}

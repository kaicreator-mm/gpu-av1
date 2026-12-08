#include "hetero/rewrite_legality.hpp"
#include <set>
#include <tuple>

namespace hetero {
namespace {
using R=RewriteStatus;
bool access_equal(const DataAccess& a,const DataAccess& b){
    return std::tie(a.data,a.offset,a.bytes,a.write)==std::tie(b.data,b.offset,b.bytes,b.write);
}
bool dep_equal(const Dependency& a,const Dependency& b){return a.task==b.task&&a.kind==b.kind;}
bool version_equal(const DeclaredVersion& a,const DeclaredVersion& b){
    return std::tie(a.id,a.bytes,a.origin,a.observable,a.sealed_ephemeral)==
           std::tie(b.id,b.bytes,b.origin,b.observable,b.sealed_ephemeral);
}
bool alias_equal(const VersionAlias& a,const VersionAlias& b){return a.name==b.name&&a.target==b.target;}
bool node_equal(const SemanticNode& a,const SemanticNode& b){
    return std::tie(a.task,a.operation,a.commit_domain,a.sequence,a.equivalence,a.work_items)==
           std::tie(b.task,b.operation,b.commit_domain,b.sequence,b.equivalence,b.work_items)&&
        std::equal(a.dependencies.begin(),a.dependencies.end(),b.dependencies.begin(),b.dependencies.end(),dep_equal)&&
        std::equal(a.accesses.begin(),a.accesses.end(),b.accesses.begin(),b.accesses.end(),access_equal);
}
bool caps_equal(const SemanticNode& a,const SemanticNode& b){
    return std::equal(a.capabilities.begin(),a.capabilities.end(),b.capabilities.begin(),b.capabilities.end(),same_capability);
}
// Check the supplied graph against independently regenerated canonical
// descriptors. Do not trust optimizer-supplied edge lists or topo labels.
RewriteResult integrity(const SemanticGraph& g){
    constexpr size_t limit=4096;
    if(g.nodes.empty()||g.nodes.size()>limit||g.versions.size()>limit||
       g.aliases.size()>limit||g.edges.size()>2*limit||
       g.topological_order.size()!=g.nodes.size())return {R::bounds,0};
    std::vector<TaskDeclaration> ts;
    ts.reserve(g.nodes.size());
    for(const auto& n:g.nodes)ts.push_back(n.declaration());
    auto canonical=generate_semantic_graph({g.versions,ts,g.aliases});
    if(!canonical.graph)return {R::invalid_graph,0};
    const auto& c=*canonical.graph;
    if(!std::equal(g.versions.begin(),g.versions.end(),c.versions.begin(),c.versions.end(),version_equal))return {R::version,0};
    if(!std::equal(g.aliases.begin(),g.aliases.end(),c.aliases.begin(),c.aliases.end(),alias_equal))return {R::alias,0};
    for(size_t i=0;i<g.nodes.size();++i)
        if(!node_equal(g.nodes[i],c.nodes[i])||!caps_equal(g.nodes[i],c.nodes[i]))return {R::invalid_graph,g.nodes[i].task};
    if(g.edges!=c.edges)return {R::edge,0};
    std::map<Id,size_t> position;
    for(size_t i=0;i<g.topological_order.size();++i)
        if(!position.emplace(g.topological_order[i],i).second)return {R::order,g.topological_order[i]};
    for(const auto& n:g.nodes)if(!position.contains(n.task))return {R::order,n.task};
    for(const auto& e:g.edges)if(position.at(e.from)>=position.at(e.to))return {R::order,e.to};
    return {R::valid,0};
}
}
RewriteResult verify_identity_rewrite(const SemanticGraph& a,const SemanticGraph& b,
        const HardwareProfileView& profile,std::span<const RegisteredVariant> registry){
    auto check=integrity(a);if(!check)return check;
    check=integrity(b);if(!check)return check;
    if(!std::equal(a.versions.begin(),a.versions.end(),b.versions.begin(),b.versions.end(),version_equal))return {R::version,0};
    if(!std::equal(a.aliases.begin(),a.aliases.end(),b.aliases.begin(),b.aliases.end(),alias_equal))return {R::alias,0};
    if(a.nodes.size()!=b.nodes.size())return {R::task,0};
    if(a.edges!=b.edges)return {R::edge,0};
    for(size_t i=0;i<a.nodes.size();++i){
        const auto& x=a.nodes[i];const auto& y=b.nodes[i];
        if(!node_equal(x,y))return {R::task,x.task};
        for(const auto& cap:y.capabilities){
            if(std::none_of(x.capabilities.begin(),x.capabilities.end(),
                  [&](const auto& old){return same_capability(old,cap);})||
               admit_variant(profile,y.declaration(),cap,registry)!=VariantAdmission::eligible)
                return {R::capability,x.task};
        }
    }
    return {R::valid,0};
}
}

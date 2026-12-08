#include "hetero/semantic_graph.hpp"
#include <set>
#include <tuple>

namespace hetero {
SemanticGeneration generate_semantic_graph(const GraphDeclarationView& declaration){
    using S=DeclarationStatus;
    auto status=validate_declaration(declaration);
    if(status!=S::valid)return {status,{}};
    SemanticGraph g;
    g.versions.assign(declaration.versions.begin(),declaration.versions.end());
    g.aliases.assign(declaration.aliases.begin(),declaration.aliases.end());
    std::sort(g.versions.begin(),g.versions.end(),[](const auto& a,const auto& b){return a.id<b.id;});
    std::sort(g.aliases.begin(),g.aliases.end(),[](const auto& a,const auto& b){return a.name<b.name;});
    std::map<DataVersion,Id> writers;
    std::map<Id,std::map<Id,Id>> domains;
    for(const auto& d:declaration.tasks){
        const auto& t=d.semantic;
        SemanticNode n{t.task,t.operation,t.commit_domain,t.sequence,d.equivalence,t.work_items,
            {t.dependencies.begin(),t.dependencies.end()},{t.accesses.begin(),t.accesses.end()},
            {d.capabilities.begin(),d.capabilities.end()}};
        std::sort(n.dependencies.begin(),n.dependencies.end(),[](const auto& a,const auto& b){return std::tie(a.task,a.kind)<std::tie(b.task,b.kind);});
        n.dependencies.erase(std::unique(n.dependencies.begin(),n.dependencies.end(),[](const auto& a,const auto& b){return a.task==b.task&&a.kind==b.kind;}),n.dependencies.end());
        std::sort(n.capabilities.begin(),n.capabilities.end(),[](const auto& a,const auto& b){return std::tie(a.device,a.implementation)<std::tie(b.device,b.implementation);});
        // Access order is observable to existing provider handlers.
        for(const auto& a:n.accesses)if(a.write)writers.emplace(a.data,n.task);
        if(n.commit_domain)domains[n.commit_domain].emplace(n.sequence,n.task);
        g.nodes.push_back(std::move(n));
    }
    std::sort(g.nodes.begin(),g.nodes.end(),[](const auto& a,const auto& b){return a.task<b.task;});
    std::set<SemanticEdge> edges;
    for(const auto& n:g.nodes){
        for(const auto& d:n.dependencies)edges.insert({d.task,n.task,d.kind,SemanticEdgeOrigin::explicit_dependency,{}});
        for(const auto& a:n.accesses)if(!a.write){
            auto w=writers.find(a.data);
            if(w!=writers.end())edges.insert({w->second,n.task,DependencyKind::published,SemanticEdgeOrigin::data_publication,a.data});
        }
    }
    for(const auto& [domain,sequence]:domains){
        (void)domain;Id previous=0;
        for(const auto& [ordinal,id]:sequence){
            (void)ordinal;
            if(previous)edges.insert({previous,id,DependencyKind::committed,SemanticEdgeOrigin::commit_order,{}});
            previous=id;
        }
    }
    g.edges.assign(edges.begin(),edges.end());
    // Topological order of the conservative validation union. Deduplicate
    // precedence for indegrees but preserve typed edges for consumers.
    std::map<Id,std::set<Id>> children;
    std::map<Id,size_t> indegree;
    for(const auto& n:g.nodes)indegree.emplace(n.task,0);
    for(const auto& e:g.edges)if(children[e.from].insert(e.to).second)++indegree.at(e.to);
    std::set<Id> ready;
    for(const auto& [id,count]:indegree)if(!count)ready.insert(id);
    while(!ready.empty()){
        Id id=*ready.begin();ready.erase(ready.begin());g.topological_order.push_back(id);
        auto it=children.find(id);
        if(it!=children.end())for(auto child:it->second)if(--indegree.at(child)==0)ready.insert(child);
    }
    if(g.topological_order.size()!=g.nodes.size())return {S::cycle,{}};
    return {S::valid,std::move(g)};
}
}

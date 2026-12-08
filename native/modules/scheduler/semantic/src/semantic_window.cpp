#include "hetero/semantic_window.hpp"
#include <limits>

namespace hetero {
SemanticGeneration expand_semantic_graph(const SealedExpansion& e){
    using S=DeclarationStatus;
    constexpr size_t limit=4096;
    if(!e.sealed||e.choices.size()>64)return {S::bounds,{}};
    std::vector<DeclaredVersion> versions;
    std::vector<TaskDeclaration> tasks;
    std::vector<VersionAlias> aliases;
    size_t remaining=limit;
    auto append=[&](const GraphDeclarationView& d){
        if(d.versions.size()>limit-versions.size()||d.tasks.size()>limit-tasks.size()||
           d.aliases.size()>limit-aliases.size())return false;
        for(const auto& t:d.tasks){
            for(size_t n:{t.semantic.dependencies.size(),t.semantic.accesses.size(),t.capabilities.size()}){
                if(n>remaining)return false;
                remaining-=n;
            }
        }
        versions.insert(versions.end(),d.versions.begin(),d.versions.end());
        tasks.insert(tasks.end(),d.tasks.begin(),d.tasks.end());
        aliases.insert(aliases.end(),d.aliases.begin(),d.aliases.end());
        return true;
    };
    if(!append(e.common))return {S::bounds,{}};
    std::set<Id> choices;
    for(const auto& c:e.choices){
        if(!c.id||!choices.insert(c.id).second||!c.selected||c.alternatives.size()>8||
           *c.selected>=c.alternatives.size())return {S::task,{}};
        if(!append(c.alternatives[*c.selected]))return {S::bounds,{}};
    }
    return generate_semantic_graph({versions,tasks,aliases});
}
WindowGeneration SemanticWindowCompiler::compile(Id generation,const SealedExpansion& e,
                                                  std::span<const DataVersion> requested){
    using W=WindowStatus;
    auto reject=[](W s){return WindowGeneration{s,DeclarationStatus::valid,{}};};
    constexpr size_t max_objects=4096,max_domains=4096,max_exports=4096;
    if(!session_)return reject(W::session);
    if(generation_==std::numeric_limits<Id>::max()||generation!=generation_+1)return reject(W::generation);
    if(requested.size()>max_exports)return reject(W::budget);
    auto result=expand_semantic_graph(e);
    if(!result.graph)return {W::declaration,result.status,{}};
    auto& g=*result.graph;
    auto next_latest=latest_,next_commits=commits_;
    Id next_task=last_task_;
    for(const auto& n:g.nodes){
        if(n.task<=last_task_)return reject(W::stale_task);
        next_task=std::max(next_task,n.task);
        if(n.commit_domain){
            auto prev=commits_.find(n.commit_domain);
            if(prev!=commits_.end()&&n.sequence<=prev->second)return reject(W::commit_order);
            auto [it,inserted]=next_commits.emplace(n.commit_domain,n.sequence);
            if(!inserted)it->second=std::max(it->second,n.sequence);
        }
    }
    for(const auto& v:g.versions){
        if(v.id.session!=session_)return reject(W::session);
        auto prev=latest_.find(v.id.object);
        if(prev!=latest_.end()&&v.id.version<=prev->second){
            if(v.origin!=VersionOrigin::external)return reject(W::stale_version);
            auto x=exports_.find(v.id);
            if(x==exports_.end()||x->second.bytes!=v.bytes||
               x->second.observable!=v.observable||v.sealed_ephemeral)return reject(W::import);
        }
        auto [it,inserted]=next_latest.emplace(v.id.object,v.id.version);
        if(!inserted)it->second=std::max(it->second,v.id.version);
    }
    if(next_latest.size()>max_objects||next_commits.size()>max_domains)return reject(W::budget);
    std::map<DataVersion,DeclaredVersion> next_exports;
    std::vector<DeclaredVersion> exported;
    for(auto id:requested){
        auto it=std::lower_bound(g.versions.begin(),g.versions.end(),id,[](const auto& a,auto b){return a.id<b;});
        if(it==g.versions.end()||it->id!=id||it->sealed_ephemeral||
           !next_exports.emplace(id,*it).second)return reject(W::export_version);
    }
    for(const auto& [id,v]:next_exports){(void)id;exported.push_back(v);}
    // Do not change cursor state until the complete owned result exists.
    SemanticWindow window{generation,generation_,std::move(g),std::move(exported)};
    latest_.swap(next_latest);commits_.swap(next_commits);exports_.swap(next_exports);
    last_task_=next_task;generation_=generation;
    return {W::ok,DeclarationStatus::valid,std::move(window)};
}
}

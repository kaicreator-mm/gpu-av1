#pragma once
#include "hetero/contracts.hpp"
#include <algorithm>
#include <set>

namespace hetero {
// Application declarations reuse canonical DataVersion and SemanticTask.
// No placement, physical aliasing, event proof or admission authority here.
// All views borrow immutable caller-owned storage for a sealed frontier.
enum class VersionOrigin:uint8_t {external,produced};
struct DeclaredVersion {
    DataVersion id{};
    uint64_t bytes{};
    VersionOrigin origin{};
    bool observable{},sealed_ephemeral{};
};
// Logical names refer to the SAME immutable identity, never another
// allocation or version. Consumers declare accesses using canonical IDs.
// Subrange writes and unknown physical aliasing remain unsupported.
struct VersionAlias {Id name{};DataVersion target{};};
struct TaskDeclaration {
    SemanticTask semantic;
    Id equivalence{};
    std::span<const Capability> capabilities;
};
struct GraphDeclarationView {
    std::span<const DeclaredVersion> versions;
    std::span<const TaskDeclaration> tasks;
    std::span<const VersionAlias> aliases;
};
enum class DeclarationStatus:uint8_t {
    valid,bounds,version,alias,task,capability,access,writer,dependency,commit,cycle
};
inline std::optional<DataVersion> resolve_alias(const GraphDeclarationView& g,Id name) noexcept {
    std::optional<DataVersion> target;
    for(const auto& a:g.aliases)if(a.name==name){
        if(target)return {};
        target=a.target;
    }
    return target;
}
// Validation only: G01 owns materializing the semantic DAG. Use the same
// whole-version producer rule as the existing Planner; do not generate
// physical edges or infer arbitrary equivalence. Bound work up front.
inline DeclarationStatus validate_declaration(const GraphDeclarationView& g){
    using S=DeclarationStatus;
    constexpr size_t limit=4096;
    if(g.tasks.empty()||g.tasks.size()>limit||g.versions.size()>limit||g.aliases.size()>limit)return S::bounds;
    size_t remaining=limit;
    auto charge=[&](size_t n){if(n>remaining)return false;remaining-=n;return true;};
    for(const auto& t:g.tasks){
        if(t.capabilities.size()>8||!charge(t.semantic.dependencies.size())||
           !charge(t.semantic.accesses.size())||!charge(t.capabilities.size()))return S::bounds;
    }
    std::map<DataVersion,const DeclaredVersion*> versions;
    for(const auto& v:g.versions){
        if(!v.id.session||!v.id.object||!v.id.version||!v.bytes||
           (v.origin!=VersionOrigin::external&&v.origin!=VersionOrigin::produced)||
           (v.observable&&v.sealed_ephemeral)||!versions.emplace(v.id,&v).second)return S::version;
    }
    std::set<Id> names;
    for(const auto& a:g.aliases)if(!a.name||!versions.contains(a.target)||!names.insert(a.name).second)return S::alias;
    std::map<Id,const TaskDeclaration*> tasks;
    std::map<DataVersion,Id> writers;
    std::map<Id,std::map<Id,Id>> domains;
    for(const auto& t:g.tasks){
        const auto& q=t.semantic;
        if(!valid_task(q)||!t.equivalence||!tasks.emplace(q.task,&t).second)return S::task;
        if(q.commit_domain&&!domains[q.commit_domain].emplace(q.sequence,q.task).second)return S::commit;
        if(t.capabilities.empty())return S::capability;
        std::set<std::pair<Id,Id>> variants;
        for(const auto& c:t.capabilities)
            if(c.operation!=q.operation||c.equivalence!=t.equivalence||!c.device||!c.implementation||
               (c.kind!=DeviceKind::cpu&&c.kind!=DeviceKind::cuda)||
               !c.min_items||c.min_items>c.max_items||!c.resources.valid()||
               !variants.emplace(c.device,c.implementation).second)return S::capability;
        for(const auto& a:q.accesses){
            auto it=versions.find(a.data);
            if(it==versions.end()||a.offset>it->second->bytes||a.bytes>it->second->bytes-a.offset)return S::access;
            if(a.write&&(a.offset||a.bytes!=it->second->bytes||it->second->origin!=VersionOrigin::produced||
                         !writers.emplace(a.data,q.task).second))return S::writer;
        }
    }
    for(const auto& [id,v]:versions)
        if(v->origin==VersionOrigin::produced&&!writers.contains(id))return S::writer;
    // Validate the union of explicit semantic, data and ordered commit
    // precedence, without assigning execution phases or resource placement.
    std::map<Id,std::set<Id>> parents;
    for(const auto& [id,t]:tasks){
        auto& p=parents[id];
        for(const auto& d:t->semantic.dependencies){
            if(!tasks.contains(d.task)||(d.kind!=DependencyKind::computed&&
                d.kind!=DependencyKind::published&&d.kind!=DependencyKind::committed))return S::dependency;
            p.insert(d.task);
        }
        for(const auto& a:t->semantic.accesses)if(!a.write){
            auto w=writers.find(a.data);
            if(w!=writers.end()){
                if(w->second==id)return S::writer;
                p.insert(w->second);
            }
        }
    }
    for(const auto& [domain,seq]:domains){
        (void)domain;Id previous=0;
        for(const auto& [ordinal,id]:seq){(void)ordinal;if(previous)parents[id].insert(previous);previous=id;}
    }
    std::map<Id,std::vector<Id>> children;
    std::map<Id,size_t> indegree;
    std::vector<Id> ready;
    for(const auto& [id,p]:parents){
        indegree[id]=p.size();if(p.empty())ready.push_back(id);
        for(auto pred:p)children[pred].push_back(id);
    }
    for(size_t i=0;i<ready.size();++i){
        auto it=children.find(ready[i]);if(it==children.end())continue;
        for(auto child:it->second)if(--indegree.at(child)==0)ready.push_back(child);
    }
    return ready.size()==tasks.size()?S::valid:S::cycle;
}
}

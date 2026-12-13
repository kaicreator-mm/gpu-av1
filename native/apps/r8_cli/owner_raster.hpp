#pragma once
#include "gav1/inter_semantic.hpp"
#include "hetero/host_profile.hpp"
#include <algorithm>
#include <stdexcept>
#include <array>
#include <sched.h>

namespace gav1::cli {
inline void raster_require(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
// AV1-specific synchronous owner executor for the already generated
// read-only raster window. No optimizer, cost registry, device plan or
// additional workers for a fixed single-CPU ordered RD phase. Not a
// replacement for the general generated physical executor / fault gate.
struct OwnerRasterReceipt {uint64_t numeric{},computes{},commits{},ordered{};};
inline OwnerRasterReceipt owner_raster(const hetero::SemanticWindow& window,
        const InterFrontier& f,std::span<const hetero::Id> ids,
        const hetero::HostSnapshot& host,const hetero::ResourceProfile& profile) {
    using namespace hetero;
    const auto& g=window.graph;
    const size_t n=ids.size();
    raster_require(window.generation&&window.required_predecessor+1==window.generation&&
        n>0&&n<=8&&n==f.tasks.size()&&n==g.nodes.size()&&n==g.topological_order.size()&&
        !f.finalization&&g.aliases.empty()&&g.versions.size()==f.bindings.size(),"owner raster extent");
    raster_require(profile.cpu_ids.size()==1&&sched_getcpu()==profile.cpu_ids.front()&&
        profile.snapshot==host.generation&&!profile.gpu_admitted&&
        profile.admitted[Resource::host_bytes]==256ULL*1024*1024&&
        profile.admitted[Resource::cpu_lanes]>=1&&profile.admitted[Resource::task_slots]>=1&&
        profile.admitted[Resource::event_slots]>=1,"owner raster host admission");
    uint64_t resident=0;
    for(auto& v:g.versions){
        raster_require(v.origin==VersionOrigin::external&&!v.observable&&!v.sealed_ephemeral,"owner read-only version");
        auto it=std::find_if(f.bindings.begin(),f.bindings.end(),[&](auto& b){return Id(b.role)+1==v.id.object;});
        raster_require(it!=f.bindings.end()&&!it->writer&&!it->output&&it->input.data()&&
                it->bytes==v.bytes&&it->input.size()==v.bytes,"owner exact backing");
        resident+=v.bytes;
    }
    raster_require(resident<=64ULL*1024*1024,"owner resident bound");
    for(size_t i=0;i<f.bindings.size();++i)for(size_t j=0;j<i;++j){
        auto a=f.bindings[i].input,b=f.bindings[j].input;
        auto x=reinterpret_cast<uintptr_t>(a.data()),y=reinterpret_cast<uintptr_t>(b.data());
        raster_require(x<=y?y-x>=a.size():x-y>=b.size(),"owner nonalias");
    }
    std::array<const SemanticNode*,8> nodes{};
    auto index=[&](Id id){auto it=std::find(ids.begin(),ids.end(),id);raster_require(it!=ids.end(),"owner task identity");return size_t(it-ids.begin());};
    // Validate the full actual graph before executing any owner callback.
    for(auto& node:g.nodes){
        size_t i=index(node.task);const auto& t=f.tasks[i];
        raster_require(!nodes[i]&&bool(t.run)&&t.items==node.work_items&&node.capabilities.size()==1&&
                (t.stage==InterStage::numeric||t.stage==InterStage::rd_context||t.stage==InterStage::intra_rd),
                "owner raster body");
        const auto& cap=node.capabilities[0];
        raster_require(cap.operation==7101+Id(t.stage)&&cap.implementation==cap.operation&&cap.kind==DeviceKind::cpu&&
                cap.device==1&&!cap.batch&&!cap.fuse&&!cap.split,"owner exact capability");
        raster_require(bool(t.commit)==(f.split_rd&&t.stage==InterStage::rd_context)&&
                bool(node.commit_domain)==(t.stage!=InterStage::numeric)&&node.commit_domain<=1,
                "owner ordered body");
        for(auto& a:node.accesses){
            auto v=std::find_if(g.versions.begin(),g.versions.end(),[&](auto& v){return v.id==a.data;});
            raster_require(v!=g.versions.end()&&!a.write&&!a.offset&&a.bytes==v->bytes,"owner exact read");
        }
        for(auto dep:node.dependencies){raster_require(dep.task!=node.task,"owner self dependency");index(dep.task);}
        if(f.numeric_group&&t.stage==InterStage::numeric)raster_require(node.dependencies.empty()&&!node.commit_domain,"owner independent numeric");
        nodes[i]=&node;
    }
    std::array<bool,8> computed{},committed{},seen{};
    Id sequence=0;
    // Independently prove the generated order before numerical work.
    for(auto id:g.topological_order){
        size_t i=index(id);raster_require(nodes[i]&&!seen[i],"owner topology");
        for(auto dep:nodes[i]->dependencies){
            const size_t j=index(dep.task);
            raster_require(seen[j]&&(dep.kind==DependencyKind::computed||
                (dep.kind==DependencyKind::committed&&nodes[j]->commit_domain)),"owner predecessor");
        }
        if(nodes[i]->commit_domain){raster_require(nodes[i]->sequence>sequence,"owner sequence");sequence=nodes[i]->sequence;}
        seen[i]=true;
    }
    OwnerRasterReceipt r;
    if(f.numeric_group){
        raster_require(f.split_rd,"owner grouped numeric scope");f.numeric_group();
        for(size_t i=0;i<n;++i)if(f.tasks[i].stage==InterStage::numeric){computed[i]=true;++r.computes;++r.numeric;}
    }
    for(auto id:g.topological_order){
        size_t i=index(id);const auto& t=f.tasks[i];
        for(auto dep:nodes[i]->dependencies)raster_require(dep.kind==DependencyKind::computed?computed[index(dep.task)]:committed[index(dep.task)],"owner actual dependency");
        if(!computed[i]){t.run();computed[i]=true;++r.computes;if(t.stage==InterStage::numeric)++r.numeric;}
        if(nodes[i]->commit_domain){if(t.commit){t.commit();++r.commits;}committed[i]=true;++r.ordered;}
    }
    raster_require(r.computes==n&&(!f.split_rd||r.commits==r.numeric),"owner raster retirement");
    return r;
}
}

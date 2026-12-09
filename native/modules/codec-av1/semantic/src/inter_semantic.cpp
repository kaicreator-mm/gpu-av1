#include "gav1/inter_semantic.hpp"
#include <stdexcept>
namespace gav1 {
using namespace hetero;
SemanticGeneration declare_inter_frontier(Id session,const InterFrontier& f){
    if(!session||f.tasks.empty()||f.tasks.size()>8||f.tasks.size()%2)return {DeclarationStatus::bounds,{}};
    std::vector<DeclaredVersion> versions;
    std::vector<DataAccess> reads;
    for(size_t k=0;k<6;++k){
        const auto bytes=k<3?f.source_bytes[k]:f.reference_bytes[k-3];
        if(!bytes)return {DeclarationStatus::version,{}};
        DataVersion v{session,k+1,1};versions.push_back({v,bytes,VersionOrigin::external,false,false});reads.push_back({v,0,bytes,false});
    }
    // Actual CPU only; explicit capability identity for each real body.
    Credits numeric{},rd{};
    for(auto* c:{&numeric,&rd}){(*c)[Resource::cpu_lanes]=1;(*c)[Resource::task_slots]=1;(*c)[Resource::event_slots]=1;(*c)[Resource::host_bytes]=512*1024;}
    std::array<Capability,2> caps{{{7101,7101,7101,1,DeviceKind::cpu,7,35,false,false,false,numeric},
                                     {7102,7102,7102,1,DeviceKind::cpu,1,1,false,false,false,rd}}};
    std::array<std::vector<Dependency>,8> deps;
    std::vector<TaskDeclaration> decls;
    for(size_t i=0;i<f.tasks.size();++i){
        const auto& t=f.tasks[i];const bool num=i%2==0;
        if(!t.run||!t.ordinal||t.ordinal>510||t.id!=2*t.ordinal-(num?1:0)||
           t.stage!=(num?InterStage::numeric:InterStage::rd_context)||
           (num?(t.items!=7&&t.items!=35):t.items!=1)||
           (i&&t.ordinal!=f.tasks[i-1].ordinal+(num?1:0)))return {DeclarationStatus::task,{}};
        if(!num){
            deps[i].push_back({t.id-1,DependencyKind::computed});
            // Prior RD body really updates raster context, reconstruction,
            // and symbol ledger before returning. Do not confuse this with
            // commit-order-only edges or speculate across it.
            if(i>1)deps[i].push_back({t.id-2,DependencyKind::computed});
        }
        auto& cap=caps[num?0:1];
        decls.push_back({{t.id,cap.operation,num?0u:1u,num?0:t.ordinal,deps[i],reads,t.items},cap.equivalence,{&cap,1}});
    }
    return generate_semantic_graph({versions,decls,{}});
}
}

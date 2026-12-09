#include "gav1/inter_semantic.hpp"
#include <algorithm>
namespace gav1 {
using namespace hetero;
SemanticGeneration declare_inter_frontier(Id session,const InterFrontier& f){
    const bool inter=std::any_of(f.reference_bytes.begin(),f.reference_bytes.end(),[](size_t n){return n!=0;});
    if(!session||f.tasks.empty()||f.tasks.size()>8||
       (f.finalization?f.tasks.size()!=4:inter?f.tasks.size()%2!=0:f.tasks.size()>4))return {DeclarationStatus::bounds,{}};
    std::vector<DeclaredVersion> versions;std::vector<DataAccess> reads;
    for(size_t k=0;k<(inter?6u:3u);++k){
        const auto bytes=k<3?f.source_bytes[k]:f.reference_bytes[k-3];
        if(!bytes)return {DeclarationStatus::version,{}};
        if(!f.finalization){DataVersion v{session,k+1,1};versions.push_back({v,bytes,VersionOrigin::external,false,false});reads.push_back({v,0,bytes,false});}
    }
    std::array<Capability,8> caps{};
    for(size_t i=0;i<caps.size();++i){
        Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
        // Numeric payload envelope only, not full heap accounting.
        if(i<2)c[Resource::host_bytes]=512*1024;
        Id op=7101+i;caps[i]={op,op,op,1,DeviceKind::cpu,1,i==0?35u:i==3?510u*6977u:1u,false,false,false,c};
    }
    caps[0].min_items=7;
    std::array<std::vector<Dependency>,8> deps;
    std::vector<TaskDeclaration> decls;
    for(size_t i=0;i<f.tasks.size();++i){
        const auto& t=f.tasks[i];const bool num=inter&&i%2==0;
        if(!t.run||!t.ordinal||t.ordinal>511)return {DeclarationStatus::task,{}};
        bool ordered=false;
        if(f.finalization){
            if(t.ordinal<2||t.id!=2*(t.ordinal-1)+1+i||t.stage!=InterStage(unsigned(InterStage::entropy)+i)||
               t.ordinal!=f.tasks.front().ordinal||!t.items||(i?t.items!=1:t.items>510u*(inter?6977u:3461u)))return {DeclarationStatus::task,{}};
            if(i)deps[i].push_back({t.id-1,DependencyKind::computed});
            ordered=i==3;
        }else if(inter){
            if(t.ordinal>510||t.id!=2*t.ordinal-(num?1:0)||t.stage!=(num?InterStage::numeric:InterStage::rd_context)||
               (num?(t.items!=7&&t.items!=35):t.items!=1)||(i&&t.ordinal!=f.tasks[i-1].ordinal+(num?1:0)))return {DeclarationStatus::task,{}};
            if(!num){deps[i].push_back({t.id-1,DependencyKind::computed});if(i>1)deps[i].push_back({t.id-2,DependencyKind::computed});ordered=true;}
        }else{
            if(t.ordinal>510||t.id!=t.ordinal||t.stage!=InterStage::intra_rd||t.items!=1||(i&&t.ordinal!=f.tasks[i-1].ordinal+1))return {DeclarationStatus::task,{}};
            if(i)deps[i].push_back({t.id-1,DependencyKind::computed});
            ordered=true;
        }
        auto& cap=caps.at(unsigned(t.stage));
        decls.push_back({{t.id,cap.operation,ordered?1u:0u,ordered?t.ordinal:0,deps[i],reads,t.items},cap.equivalence,{&cap,1}});
    }
    return generate_semantic_graph({versions,decls,{}});
}
}

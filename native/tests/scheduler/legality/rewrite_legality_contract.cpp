#include "hetero/rewrite_legality.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void need(bool ok,const char* why){++checks;if(!ok)throw std::runtime_error(why);}}
int main(){
    using R=RewriteStatus;
    HostSnapshot host{};host.generation=1;host.lanes={{0,0,0},{1,0,1}};
    host.available_bytes=1024*1024;host.memory_available_known=true;host.avx2=true;
    ResourceProfile p{};p.snapshot=1;p.cpu_ids={0,1};p.physical_cores=2;p.avx2=true;
    p.admitted[Resource::cpu_lanes]=2;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=4;
    p.admitted[Resource::host_bytes]=65536;
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,2,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,65536,64}}};
    HardwareProfileView hw{1,host,p,hd,hs,{}};
    Credits cr{};cr[Resource::cpu_lanes]=cr[Resource::task_slots]=cr[Resource::event_slots]=1;cr[Resource::host_bytes]=16;
    std::array<Capability,2> caps{{{10,1,10,1,DeviceKind::cpu,1,8,false,true,false,cr},
                                   {10,2,10,1,DeviceKind::cpu,1,8,false,true,false,cr}}};
    std::array<RegisteredVariant,2> reg{{{caps[0],{},ReaderProofMode::terminal},{caps[1],{CpuIsa::avx2,{},false,false},ReaderProofMode::terminal}}};
    DataVersion in{1,1,1},l{1,2,1},r{1,3,1},out{1,4,1};
    std::array<DeclaredVersion,4> vs{{{in,8,VersionOrigin::external,false,true},{l,8,VersionOrigin::produced,false,true},
        {r,8,VersionOrigin::produced,false,true},{out,8,VersionOrigin::produced,true,false}}};
    std::array<DataAccess,2> a{{{in,0,8,false},{l,0,8,true}}},b{{{in,0,8,false},{r,0,8,true}}};
    std::array<DataAccess,3> z{{{l,0,8,false},{r,0,8,false},{out,0,8,true}}};
    std::array<Dependency,1> dep{{{1,DependencyKind::computed}}};
    std::array<TaskDeclaration,3> ts{{{{1,10,9,1,{},a,1},10,caps},
        {{2,10,8,1,{},b,1},10,caps},{{3,10,9,2,dep,z,2},10,caps}}};
    std::array<VersionAlias,1> aliases{{{1,in}}};
    auto made=generate_semantic_graph({vs,ts,aliases});need(made.graph.has_value(),"source graph");
    const auto& g=*made.graph;
    auto q=g;
    auto verify=[&](R wanted,const char* why){need(verify_identity_rewrite(g,q,hw,reg).status==wanted,why);};
    verify(R::valid,"unchanged");
    q.topological_order={2,1,3};verify(R::valid,"independent reorder");
    for(auto& n:q.nodes)n.capabilities.erase(n.capabilities.begin());
    verify(R::valid,"registered subset");
    auto legal=q;
    q.topological_order={3,1,2};verify(R::order,"dependency inversion");
    q=legal;q.topological_order={1,1,3};verify(R::order,"duplicate task order");
    q=legal;q.edges.pop_back();verify(R::edge,"missing edge");
    q=legal;q.edges[0].phase=DependencyKind::committed;verify(R::edge,"forged phase");
    q=legal;q.edges[0].from=99;verify(R::edge,"forged predecessor");
    q=legal;q.versions.back().observable=false;verify(R::version,"observable change");
    q=legal;q.versions.back().sealed_ephemeral=true;verify(R::invalid_graph,"observable retirement");
    q=legal;q.aliases[0].target=l;verify(R::alias,"alias change");
    q=legal;q.nodes[0].work_items=2;verify(R::task,"work changed");
    q=legal;q.nodes[0].capabilities[0].resources[Resource::host_bytes]=8;verify(R::capability,"undercharged candidate");
    q=legal;q.nodes[0].capabilities[0].implementation=99;verify(R::capability,"unknown implementation");
    q=legal;p.avx2=false;verify(R::capability,"unadmitted ISA");p.avx2=true;
    reg[1].reader_proof=ReaderProofMode::separate_provider_event;verify(R::capability,"metadata-only reader proof");
    reg[1].reader_proof=ReaderProofMode::terminal;
    reg[1].capability.resources[Resource::host_bytes]=8;verify(R::capability,"registry mismatch");
    reg[1].capability=caps[1];
    q=legal;q.nodes[2].dependencies[0].kind=DependencyKind::published;verify(R::edge,"descriptor phase change");
    q=legal;q.nodes[2].accesses[0].offset=1;q.nodes[2].accesses[0].bytes=7;verify(R::task,"access extent change");
    q=legal;std::swap(q.nodes[2].accesses[0],q.nodes[2].accesses[1]);verify(R::task,"argument order changed");
    // Reference execution, never provider proof: same numeric semantics
    // under two independently legal orders and chosen registered variants.
    auto run=[](const SemanticGraph& graph){
        std::map<DataVersion,uint64_t> value{{{1,1,1},7}};
        for(Id id:graph.topological_order){
            const auto& n=*std::find_if(graph.nodes.begin(),graph.nodes.end(),[&](const auto& x){return x.task==id;});
            auto v=value.at(n.accesses[0].data);
            if(id==1)v*=2;else if(id==2)v+=3;else v+=value.at(n.accesses[1].data);
            value.emplace(n.accesses.back().data,v);
        }
        return value.at({1,4,1});
    };
    need(run(g)==24&&run(legal)==24,"differential oracle");
    std::cout<<"identity rewrite legality: "<<checks<<" checks, oracle=24\n";
}

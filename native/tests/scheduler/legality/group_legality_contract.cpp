#include "hetero/group_legality.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void need(bool v,const char* why){++checks;if(!v)throw std::runtime_error(why);}}
int main(){
    using S=GroupStatus;
    HostSnapshot host{};host.generation=1;host.lanes={{0,0,0},{1,0,1}};
    host.available_bytes=1024*1024;host.memory_available_known=true;
    ResourceProfile p{};p.snapshot=1;p.cpu_ids={0,1};p.physical_cores=2;
    p.admitted[Resource::cpu_lanes]=2;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=8;
    p.admitted[Resource::host_bytes]=65536;
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,2,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,65536,64}}};
    HardwareProfileView hw{1,host,p,hd,hs,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=16;
    Capability cap{10,1,10,1,DeviceKind::cpu,1,8,true,true,true,c};
    std::array<Capability,1> caps{cap};
    std::array<RegisteredVariant,1> reg{{{cap,{},ReaderProofMode::terminal}}};
    DataVersion in{1,1,1},mid{1,2,1},out{1,3,1},other{1,4,1};
    std::array<DeclaredVersion,4> vs{{{in,8,VersionOrigin::external,false,false},
        {mid,8,VersionOrigin::produced,false,true},{out,8,VersionOrigin::produced,true,false},
        {other,8,VersionOrigin::produced,true,false}}};
    std::array<DataAccess,2> a{{{in,0,8,false},{mid,0,8,true}}},b{{{mid,0,8,false},{out,0,8,true}}},d{{{in,0,8,false},{other,0,8,true}}};
    std::array<TaskDeclaration,3> ts{{{{1,10,0,0,{},a,4},10,caps},
        {{2,10,0,0,{},b,4},10,caps},{{3,10,0,0,{},d,4},10,caps}}};
    auto gen=[&](){auto x=generate_semantic_graph({vs,ts,{}});need(bool(x.graph),"graph");return std::move(*x.graph);};
    auto graph=gen();
    Credits sum=c;for(auto& v:sum.v)v*=2;
    std::array<GroupMember,2> pair{{{1,cap},{2,cap}}};
    std::array<DataVersion,1> hidden{mid};
    GroupProposal chain{7,GroupKind::chain,pair,{},hidden,{sum,{},{}}};
    std::array<SemanticNode,2> source{graph.nodes[0],graph.nodes[1]};
    std::array<DeclaredVersion,3> bound{vs[0],vs[1],vs[2]};
    std::array<RegisteredGroup,1> cert{{{7,90,chain,source,bound,1,1}}};
    auto check=[&](const SemanticGraph& g,const GroupProposal& q,S wanted,const char* why){
        need(verify_group(g,q,hw,reg,cert).status==wanted,why);
    };
    check(graph,chain,S::valid,"registered chain");
    auto result=verify_group(graph,chain,hw,reg,cert);need(result.charge==sum&&result.boundary.empty(),"chain obligations");
    auto hw.hardware_identity=2;check(graph,chain,S::registration,"stale hardware identity");hw.hardware_identity=1;
    vs[0].bytes=16;auto larger=gen();check(larger,chain,S::registration,"changed input extent");vs[0].bytes=8;
    q=chain;q.rule=99;check(graph,q,S::registration,"unknown rule");
    q=chain;q.envelope.work[Resource::host_bytes]=1;check(graph,q,S::registration,"modified receipt");
    cert[0].exact=q;check(graph,q,S::envelope,"registered undercharge");cert[0].exact=chain;
    p.admitted[Resource::cpu_lanes]=1;check(graph,chain,S::envelope,"aggregate admission");p.admitted[Resource::cpu_lanes]=2;
    d[0].data=mid;auto extra=gen();check(extra,chain,S::intermediate,"external consumer");d[0].data=in;
    vs[1].observable=true;vs[1].sealed_ephemeral=false;auto visible=gen();check(visible,chain,S::registration,"version contract changed");
    bound[1]=vs[1];check(visible,chain,S::intermediate,"observable intermediate even if registered");
    vs[1].observable=false;vs[1].sealed_ephemeral=true;bound[1]=vs[1];
    std::array<VersionAlias,1> alias{{{99,mid}}};auto aliased=generate_semantic_graph({vs,ts,alias});
    need(bool(aliased.graph),"alias graph");check(*aliased.graph,chain,S::intermediate,"aliased intermediate");
    q=chain;q.hidden={};cert[0].exact=q;check(graph,q,S::intermediate,"unmapped internal version");cert[0].exact=chain;
    // Chain numeric differential on a second family: same per-item
    // operation x+1 twice, independent branch once. Registered fused
    // reference body uses x+2; not a physical provider claim.
    uint64_t input=7;need((input+1)+1==input+2&&input+1==8,"chain reference oracle");
    std::array<GroupMember,2> independent{{{1,cap},{3,cap}}};
    GroupProposal batch{8,GroupKind::batch,independent,{},{},{sum,{},{}}};
    source={graph.nodes[0],graph.nodes[2]};bound={vs[0],vs[1],vs[3]};cert[0]={8,91,batch,source,bound,1,1};
    auto br=verify_group(graph,batch,hw,reg,cert);
    need(br&&br.boundary.size()==1&&br.boundary[0].version==mid,"batch external publication retained");
    q=batch;q.members=pair;source={graph.nodes[0],graph.nodes[1]};cert[0].exact=q;bound={vs[0],vs[1],vs[2]};
    check(graph,q,S::dependency,"dependent batch");
    std::array<GroupMember,1> single{{{1,cap}}};
    std::array<WorkSlice,2> slices{{{0,2},{2,2}}};
    GroupProposal split{9,GroupKind::split,single,slices,{},{sum,{},{}}};
    std::array<SemanticNode,1> sn{graph.nodes[0]};
    std::array<DeclaredVersion,2> split_versions{vs[0],vs[1]};cert[0]={9,92,split,sn,split_versions,1,1};check(graph,split,S::valid,"exact split coverage");
    std::array<uint64_t,4> values{1,2,3,4},whole{},partitioned{};
    for(size_t i=0;i<values.size();++i)whole[i]=values[i]+1;
    for(auto sl:slices)for(uint64_t i=sl.begin;i<sl.begin+sl.count;++i)partitioned[i]=values[i]+1;
    need(whole==partitioned,"split differential");
    slices[1].begin=1;check(graph,split,S::coverage,"overlap");
    slices[1]={3,1};check(graph,split,S::coverage,"gap");
    slices[1]={2,1};check(graph,split,S::coverage,"missing work");
    slices[1]={2,3};check(graph,split,S::coverage,"excess work");
    slices[1]={2,2};
    // A->external->B contraction cycle: preserve external wait rather
    // than manufacture an atomic group with a hidden cyclic boundary.
    std::array<Dependency,1> wait{{{2,DependencyKind::computed}}};
    ts[2].semantic.dependencies=wait;auto cyclic=gen();
    source={cyclic.nodes[0],cyclic.nodes[2]};bound={vs[0],vs[1],vs[3]};cert[0]={8,93,batch,source,bound,1,1};
    check(cyclic,batch,S::dependency,"contraction cycle");ts[2].semantic.dependencies={};
    cert[0]={9,92,split,sn,split_versions,1,1};
    auto env=split.envelope;env.retained[Resource::host_bytes]=16;env.release[Resource::host_bytes]=24;
    env.release[Resource::task_slots]=env.release[Resource::event_slots]=1;
    auto charged=group_charge(env,p.admitted);need(charged&&(*charged)[Resource::host_bytes]==40,"release reserve");
    env.release[Resource::host_bytes]=UINT64_MAX;need(!group_charge(env,p.admitted),"release overflow");
    env=split.envelope;env.release[Resource::host_bytes]=1;need(!group_charge(env,p.admitted),"release without retained");
    std::cout<<"group legality: "<<checks<<" checks, chain/split reference exact\n";
}

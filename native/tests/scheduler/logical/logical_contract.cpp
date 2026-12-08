#include "hetero/logical_graph.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void need(bool x,const char* msg){++checks;if(!x)throw std::runtime_error(msg);}}
int main(){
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
    auto alternate=cap;alternate.implementation=2;
    auto unavailable=cap;unavailable.implementation=3;
    std::array<Capability,3> caps{cap,alternate,unavailable};
    std::array<RegisteredVariant,2> variants{{{cap,{},ReaderProofMode::terminal},{alternate,{},ReaderProofMode::terminal}}};
    DataVersion in{1,1,1},mid{1,2,1},out{1,3,1},side{1,4,1};
    std::array<DeclaredVersion,4> vs{{{in,32,VersionOrigin::external,false,false},
        {mid,32,VersionOrigin::produced,false,true},{out,32,VersionOrigin::produced,true,false},{side,32,VersionOrigin::produced,true,false}}};
    std::array<DataAccess,2> a{{{in,0,32,false},{mid,0,32,true}}},b{{{mid,0,32,false},{out,0,32,true}}},d{{{in,0,32,false},{side,0,32,true}}};
    std::array<TaskDeclaration,3> ts{{{{1,10,0,0,{},a,4},10,caps},{{2,10,0,0,{},b,4},10,caps},{{3,10,0,0,{},d,4},10,caps}}};
    auto gen=generate_semantic_graph({vs,ts,{}});need(bool(gen.graph),"graph");
    auto& g=*gen.graph;
    Credits sum=c;for(auto& v:sum.v)v*=2;
    std::array<GroupMember,2> chain_members{{{1,cap},{2,cap}}},batch_members{{{1,cap},{3,cap}}};
    std::array<GroupMember,1> split_members{{{1,cap}}};
    std::array<DataVersion,1> hidden{mid};std::array<WorkSlice,2> slices{{{0,2},{2,2}}};
    GroupProposal chain{7,GroupKind::chain,chain_members,{},hidden,{sum,{},{}}};
    GroupProposal batch{8,GroupKind::batch,batch_members,{},{},{sum,{},{}}};
    GroupProposal split{9,GroupKind::split,split_members,slices,{},{sum,{},{}}};
    std::array<SemanticNode,2> cn{g.nodes[0],g.nodes[1]},bn{g.nodes[0],g.nodes[2]};
    std::array<SemanticNode,1> sn{g.nodes[0]};
    std::array<DeclaredVersion,3> cv{vs[0],vs[1],vs[2]},bv{vs[0],vs[1],vs[3]};
    std::array<DeclaredVersion,2> sv{vs[0],vs[1]};
    std::array<RegisteredGroup,3> groups{{{9,90,split,sn,sv,1,1},{7,70,chain,cn,cv,1,1},{8,80,batch,bn,bv,1,1}}};
    std::array<GroupOutput,1> co{{{2,0,out,0,32}}};
    std::array<GroupOutput,2> bo{{{1,0,mid,0,32},{3,0,side,0,32}}},so{{{1,0,mid,0,16},{1,1,mid,16,16}}};
    std::array<GroupImplementation,3> impl{{{7,70,7,co},{8,80,8,bo},{9,90,9,so}}};
    auto run=[&](size_t budget=32){return generate_logical_alternatives(g,hw,variants,groups,impl,budget);};
    auto result=run();
    need(result.status==LogicalStatus::valid&&result.baseline&&result.alternatives.size()==3&&result.rejected.empty(),"all candidates");
    for(const auto& n:result.baseline->nodes)need(n.capabilities.size()==2,"retain eligible routes");
    need(g.nodes[0].capabilities.size()==3&&result.baseline->edges==g.edges,"source unchanged");
    need(result.alternatives[0].rule==7&&result.alternatives[1].rule==8&&result.alternatives[2].rule==9,"stable order");
    need(result.alternatives[1].boundary.size()==1&&result.alternatives[1].boundary[0].version==mid,"typed boundary");
    need(result.alternatives[2].charge==sum,"exact charge");
    for(const auto& x:result.alternatives)need(verify_group_outputs(g,x.proposal(),hw,variants,groups,x.mapping(),impl)==MappingStatus::valid,"owned verifier replay");
    for(const auto& x:result.alternatives)need(validate_logical_group(g,x,hw,variants,groups,impl)==LogicalHandoff::valid,"handoff");
    auto changed=result.alternatives[1];changed.boundary.clear();
    need(validate_logical_group(g,changed,hw,variants,groups,impl)==LogicalHandoff::derived_boundary,"forged derived boundary");
    changed=result.alternatives[1];changed.charge[Resource::host_bytes]=0;
    need(validate_logical_group(g,changed,hw,variants,groups,impl)==LogicalHandoff::derived_charge,"forged derived charge");
    changed=result.alternatives[0];changed.implementation=123;
    need(validate_logical_group(g,changed,hw,variants,groups,impl)==LogicalHandoff::mapping,"unknown implementation");
    changed=result.alternatives[0];changed.provider_receipt=123;
    need(validate_logical_group(g,changed,hw,variants,groups,impl)==LogicalHandoff::mapping,"unknown receipt");
    hw.hardware_identity=2;
    need(validate_logical_group(g,result.alternatives[0],hw,variants,groups,impl)==LogicalHandoff::group,"stale handoff");
    hw.hardware_identity=1;
    auto limited=run(1);need(limited.baseline&&limited.alternatives.size()==1&&limited.omitted==2,"attempt limit");
    auto zero=run(0);need(zero.baseline&&zero.alternatives.empty()&&zero.omitted==3,"baseline always retained");
    need(run(65).status==LogicalStatus::bounds,"hard budget");
    std::swap(groups[0],groups[2]);auto reorder=run(1);need(reorder.alternatives[0].rule==7,"registry order irrelevant");
    co[0].version=mid;auto bad=run();need(bad.baseline&&bad.alternatives.size()==2&&bad.rejected[0].mapping_status==MappingStatus::coverage,"bad output rejected");
    need(result.alternatives[0].outputs[0].version==out,"output owned");co[0].version=out;
    hidden[0]=side;bad=run();need(bad.alternatives.size()==2&&bad.rejected[0].reason==CandidateReject::group,"illegal hidden rejected");
    need(result.alternatives[0].hidden[0]==mid,"hidden owned");hidden[0]=mid;
    auto missing=generate_logical_alternatives(g,hw,variants,groups,std::span(impl).subspan(1));
    need(missing.baseline&&missing.rejected[0].reason==CandidateReject::missing_implementation,"missing implementation");
    std::array<GroupImplementation,4> dup{impl[0],impl[1],impl[2],impl[0]};
    auto ambiguous=generate_logical_alternatives(g,hw,variants,groups,dup);
    need(ambiguous.rejected[0].reason==CandidateReject::ambiguous_implementation,"ambiguous implementation");
    hw.hardware_identity=2;auto stale=run();need(stale.baseline&&stale.alternatives.empty()&&stale.rejected.size()==3,"stale certs");hw.hardware_identity=1;
    p.admitted[Resource::cpu_lanes]=1;auto scarce=run();need(scarce.baseline&&scarce.alternatives.empty(),"aggregate group cap");p.admitted[Resource::cpu_lanes]=2;
    auto forged=g;forged.edges.clear();need(generate_logical_alternatives(forged,hw,variants,groups,impl).status==LogicalStatus::invalid_graph,"forged edges");
    auto none=generate_logical_alternatives(g,hw,{},groups,impl);need(none.status==LogicalStatus::no_baseline&&!none.baseline&&none.unavailable_task==1,"no fallback invented");
    std::cout<<"logical alternatives: "<<checks<<" checks, baseline + three registered transformations, no physical dispatch\n";
}

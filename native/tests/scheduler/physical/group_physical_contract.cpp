#include "hetero/group_physical.hpp"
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
    Credits sum=c;for(auto& v:sum.v)v*=2;
    Capability chain_cap{20,7,20,1,DeviceKind::cpu,8,8,false,false,false,sum};
    Capability batch_cap{21,8,21,1,DeviceKind::cpu,8,8,false,false,false,sum};
    Capability split_cap{22,9,22,1,DeviceKind::cpu,4,4,false,false,false,sum};
    std::array<Capability,1> caps{cap};
    std::array<RegisteredVariant,4> variants{{{cap,{},ReaderProofMode::terminal},{chain_cap,{},ReaderProofMode::terminal},{batch_cap,{},ReaderProofMode::terminal},{split_cap,{},ReaderProofMode::terminal}}};
    DataVersion in{1,1,1},mid{1,2,1},out{1,3,1},side{1,4,1};
    std::array<DeclaredVersion,4> vs{{{in,32,VersionOrigin::external,false,true},
        {mid,32,VersionOrigin::produced,false,true},{out,32,VersionOrigin::produced,false,true},{side,32,VersionOrigin::produced,false,true}}};
    std::array<DataAccess,2> a{{{in,0,32,false},{mid,0,32,true}}},b{{{mid,0,32,false},{out,0,32,true}}},d{{{in,0,32,false},{side,0,32,true}}};
    std::array<TaskDeclaration,3> ts{{{{1,10,0,0,{},a,4},10,caps},{{2,10,0,0,{},b,4},10,caps},{{3,10,0,0,{},d,4},10,caps}}};
    auto gen=generate_semantic_graph({vs,ts,{}});need(bool(gen.graph),"graph");
    auto& g=*gen.graph;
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
    auto logical=generate_logical_alternatives(g,hw,variants,groups,impl);
    need(logical.alternatives.size()==3,"all logical candidates");
    std::array<RegisteredGroupRoute,3> bindings{{{7,70,chain_cap,8},{8,80,batch_cap,8},{9,90,split_cap,4}}};
    auto key=[&](Capability v,uint64_t items){CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=1;k.toolchain=k.driver=k.provider=1;
        k.operation=v.operation;k.implementation=v.implementation;k.equivalence=v.equivalence;k.device=v.device;
        k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;k.work_units=items;k.batch=1;k.workers=v.resources[Resource::cpu_lanes];k.slots=0;k.link=0;k.bytes=0;return k;};
    auto q=[](CostEvidenceKey k){return CostQuery{k,1,1,1,CostWindowKind::route_service};};
    auto k=key(cap,4),kc=key(chain_cap,8),kb=key(batch_cap,8),ks=key(split_cap,4);
    std::array<RouteCostQuery,3> queries{{{1,q(k)},{2,q(k)},{3,q(k)}}};
    std::array<ConservativeCost,4> policies{{{k,1,1,CostWindowKind::route_service,100},
        {kc,1,7,CostWindowKind::route_service,60},{kb,1,8,CostWindowKind::route_service,70},{ks,1,9,CostWindowKind::route_service,50}}};
    std::array<InitialReplica,1> loc{{{in,1}}};
    auto baseline=lower_baseline(g,hw,variants,loc,queries,{},{},policies);
    need(baseline.status==PhysicalStatus::valid&&baseline.plan.steps.size()==3,"baseline");
    auto lower=[&](const LogicalGroup& x,CostQuery cost){return lower_group_candidate(g,x,hw,variants,groups,impl,bindings,loc,queries,cost,{},{},{},{},policies);};
    auto a1=lower(logical.alternatives[0],q(kc)),a2=lower(logical.alternatives[1],q(kb)),a3=lower(logical.alternatives[2],q(ks));
    need(a1.status==GroupPhysicalStatus::valid&&a2.status==GroupPhysicalStatus::valid&&a3.status==GroupPhysicalStatus::valid,"three physical candidates");
    need(a1.physical.plan.steps.size()==2&&a1.physical.plan.steps[0].implementation==7&&a1.members==std::vector<Id>({1,2}),"chain identity");
    need(a1.physical.request->planning_view().data.size()==3&&a1.outputs==std::vector<GroupOutput>(co.begin(),co.end()),"hidden intermediate removed");
    need(a2.physical.plan.steps.size()==2&&a2.physical.plan.steps[0].implementation==8&&a2.physical.plan.steps[1].predecessors==std::vector<size_t>{0},"batch boundary");
    need(a3.physical.plan.steps.size()==3&&a3.physical.plan.steps[0].implementation==9&&a3.outputs.size()==2,"split complete publication");
    need(a1.physical.plan.estimated_ns<baseline.plan.estimated_ns,"group cost affects estimate");
    auto forged=logical.alternatives[1];forged.boundary.clear();
    need(lower(forged,q(kb)).status==GroupPhysicalStatus::invalid_certificate,"forged boundary");
    bindings[0].receipt=999;need(lower(logical.alternatives[0],q(kc)).status==GroupPhysicalStatus::invalid_binding,"wrong receipt");bindings[0].receipt=70;
    bindings[0].capability.resources[Resource::cpu_lanes]=1;
    need(lower(logical.alternatives[0],q(kc)).status==GroupPhysicalStatus::invalid_binding,"no undercharge");bindings[0].capability=chain_cap;
    bindings[0].work_items=4;need(lower(logical.alternatives[0],q(kc)).status==GroupPhysicalStatus::invalid_binding,"aggregate extent");bindings[0].work_items=8;
    need(lower(logical.alternatives[0],q(k)).status==GroupPhysicalStatus::planning_rejected,"no inherited constituent cost");
    need(g.nodes.size()==3&&g.versions.size()==4,"authoritative source unchanged");
    std::array<GroupCostQuery,3> group_queries{{{7,q(kc)},{8,q(kb)},{9,q(ks)}}};
    auto rank=[&](size_t budget=8){return select_physical_candidate(g,hw,variants,groups,impl,bindings,loc,queries,group_queries,{},{},{},{},policies,{},0,budget);};
    for(size_t i=0;i<3;++i){
        for(size_t j=1;j<4;++j)policies[j].upper_ns=10000;
        policies[i+1].upper_ns=1;
        auto ranked=rank();need(ranked.selected==Id(7+i)&&ranked.baseline.status==PhysicalStatus::valid&&ranked.scores.size()==4,"cost changes group choice");
    }
    for(size_t i=1;i<4;++i)policies[i].upper_ns=10000;
    need(rank().selected==0,"baseline wins expensive groups");
    auto bounded=rank(1);need(bounded.selected==0&&bounded.omitted==2&&bounded.scores.size()==2,"bounded search");
    need(rank(65).logical_status==LogicalStatus::bounds,"hard bound");
    auto empty=rank(0);need(empty.selected==0&&empty.omitted==3,"baseline retained");
    policies[1].upper_ns=1;
    group_queries[0].rule=8;
    auto duplicate=rank();need(duplicate.selected==0&&duplicate.scores[1].disposition==CandidateDisposition::missing_cost&&duplicate.scores[2].disposition==CandidateDisposition::ambiguous_cost,"missing and duplicate group query");
    group_queries[0].rule=7;
    auto no_price=select_physical_candidate(g,hw,variants,groups,impl,bindings,loc,queries,group_queries,{},{},{},{},{});
    need(!no_price.selected,"unknown all candidates");
    std::cout<<"group physical: "<<checks<<" checks, three single-group candidates, no actual group execution\n";
}

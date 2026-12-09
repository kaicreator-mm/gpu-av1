#include "hetero/strategy_search.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {size_t checks=0;void need(bool b,const char* m){++checks;if(!b)throw std::runtime_error(m);}}
int main(){
    HostSnapshot host{};host.generation=1;host.lanes={{0,0,0},{1,0,1}};
    host.available_bytes=1024*1024;host.memory_available_known=true;
    ResourceProfile p{};p.snapshot=1;p.cpu_ids={0,1};p.physical_cores=2;
    p.admitted[Resource::cpu_lanes]=2;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=8;
    p.admitted[Resource::host_bytes]=65536;
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,2,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,65536,64}}};
    HardwareProfileView hw{1,host,p,hd,hs,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Capability cap{10,1,10,1,DeviceKind::cpu,1,8,true,true,true,c};
    std::array<Capability,1> caps{cap};
    std::array<RegisteredVariant,1> variants{{{cap,{},ReaderProofMode::terminal}}};
    DataVersion in{1,1,1},mid{1,2,1},side{1,3,1},out{1,4,1};
    std::array<DeclaredVersion,4> vs{{{in,32,VersionOrigin::external,false,true},
        {mid,32,VersionOrigin::produced,false,true},{side,32,VersionOrigin::produced,false,true},{out,32,VersionOrigin::produced,false,true}}};
    std::array<DataAccess,2> a{{{in,0,32,false},{mid,0,32,true}}};
    std::array<DataAccess,2> b{{{mid,0,32,false},{side,0,32,true}}};
    std::array<DataAccess,2> d{{{side,0,32,false},{out,0,32,true}}};
    std::array<DataAccess,3> join{{{mid,0,32,false},{side,0,32,false},{out,0,32,true}}};
    std::array<Dependency,1> dep1{{{1,DependencyKind::published}}};
    std::array<Dependency,2> dep2{{{1,DependencyKind::published},{2,DependencyKind::published}}};
    CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=1;k.toolchain=k.driver=k.provider=1;
    k.operation=10;k.implementation=1;k.equivalence=10;k.device=1;k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;
    k.work_units=4;k.batch=k.workers=1;k.slots=k.link=k.bytes=0;
    CostQuery q{k,1,1,1,CostWindowKind::route_service};
    std::array<RouteCostQuery,3> queries{{{1,q},{2,q},{3,q}}};
    std::array<ConservativeCost,1> policy{{{k,1,1,CostWindowKind::route_service,100}}};
    std::array<InitialReplica,1> loc{{{in,1}}};
    for(bool fanin:{false,true}){
        b[0].data=fanin?in:mid;
        std::array<TaskDeclaration,3> ts{{
            {{1,10,0,0,{},a,4},10,caps},
            {{2,10,0,0,dep1,b,4},10,caps},
            {{3,10,0,0,dep2,fanin?std::span<const DataAccess>(join):std::span<const DataAccess>(d),4},10,caps}}};
        auto gen=generate_semantic_graph({vs,ts,{}});need(bool(gen.graph),"canonical family");
        OptimizationInput common{};common.variants=variants;common.replicas=loc;
        auto k2=k;k2.pressure=2;auto q2=q;q2.key=k2;
        std::array<RouteCostQuery,3> queries2{{{1,q2},{2,q2},{3,q2}}};
        std::array<ConservativeCost,1> policy2{{{k2,1,2,CostWindowKind::route_service,200}}};
        std::array<SearchScope,2> scopes{{{0,1,queries,{},{},{},{},policy},{1,2,queries2,{},{},{},{},policy2}}};
        auto r=search_portfolio(*gen.graph,hw,common,scopes,{});
        need(r.status==SearchStatus::valid&&r.candidates.size()==4&&r.selected==0&&r.ranked.size()==4,"explicit finite alternatives and baseline tie");
        need(r.physical(0)&&r.physical(1)&&r.physical(2)&&r.physical(3)&&r.scopes.size()==2,"all owning plans");
        need(r.scopes[0].optimization.edges.certificates.size()==2&&r.scopes[1].optimization.edges.certificates.size()==2,"certificates retained per scope");
        need(r.candidates[2].metrics.estimated_ns>r.candidates[0].metrics.estimated_ns&&r.candidates[2].metrics.host_bytes<r.candidates[0].metrics.host_bytes,"real generated latency/residency tradeoff");
        need(r.pareto.size()==4,"nondominated tied edge alternatives retained");
        auto memory=search_portfolio(*gen.graph,hw,common,scopes,{SearchObjective::host_residence});
        need(memory.selected==2&&memory.physical(2)->request->execution_view().limits.epoch_tasks==1,"task-local memory choice");
        SearchGoal bounded{};bounded.max_host_bytes=r.candidates[2].metrics.host_bytes;
        auto constrained=search_portfolio(*gen.graph,hw,common,scopes,bounded);
        need(constrained.status==SearchStatus::valid&&constrained.selected==2&&!constrained.physical(0),"goal excludes baseline without relaxing hard caps");
        bounded.max_estimated_ns=1;
        auto impossible=search_portfolio(*gen.graph,hw,common,scopes,bounded);
        need(impossible.status==SearchStatus::no_match&&!impossible.selected&&!impossible.physical(0),"explicit no match");
        scopes[1].fallback={};
        auto unknown=search_portfolio(*gen.graph,hw,common,scopes,{});
        need(unknown.selected==0&&unknown.candidates[2].disposition==SearchDisposition::rejected&&!unknown.physical(2),"unknown alternate retained as rejection");
        scopes[0].fallback={};
        auto no_base=search_portfolio(*gen.graph,hw,common,scopes,{});
        need(no_base.status==SearchStatus::no_baseline&&!no_base.selected,"missing baseline fails closed");
        scopes[0].fallback=policy;scopes[1].fallback=policy2;scopes[1].queries=queries;
        need(search_portfolio(*gen.graph,hw,common,scopes,{}).status==SearchStatus::invalid,"cross-pressure price rejected");
        scopes[1].queries=queries2;scopes[1].epoch_tasks=0;
        need(search_portfolio(*gen.graph,hw,common,scopes,{}).status==SearchStatus::invalid,"duplicate window rejected");
        scopes[1].epoch_tasks=1;common.max_groups=9;
        need(search_portfolio(*gen.graph,hw,common,scopes,{}).status==SearchStatus::bounds,"group budget");
        common.max_groups=8;common.max_removals=0;
        auto no_rewrite=search_portfolio(*gen.graph,hw,common,scopes,{});
        need(no_rewrite.status==SearchStatus::valid&&no_rewrite.ranked.size()==2&&no_rewrite.candidates[1].disposition==SearchDisposition::no_change,"no-change retained");
    }
    std::cout<<"contextual search: "<<checks<<" checks, two generated neutral families\n";
}

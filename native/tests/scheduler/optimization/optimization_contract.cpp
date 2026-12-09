#include "hetero/optimization.hpp"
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
    std::array<Dependency,1> committed{{{1,DependencyKind::committed}}};
    CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=1;k.toolchain=k.driver=k.provider=1;
    k.operation=10;k.implementation=1;k.equivalence=10;k.device=1;k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;
    k.work_units=4;k.batch=k.workers=1;k.slots=k.link=k.bytes=0;
    CostQuery q{k,1,1,1,CostWindowKind::route_service};
    std::array<RouteCostQuery,3> queries{{{1,q},{2,q},{3,q}}};
    std::array<ConservativeCost,1> policy{{{k,1,1,CostWindowKind::route_service,100}}};
    std::array<InitialReplica,1> loc{{{in,1}}};
    for(bool fanin:{false,true}){
        if(fanin)b[0].data=in;
        std::array<TaskDeclaration,3> ts{{
            {{1,10,0,0,{},a,4},10,caps},
            {{2,10,0,0,dep1,b,4},10,caps},
            {{3,10,0,0,dep2,fanin?std::span<const DataAccess>(join):std::span<const DataAccess>(d),4},10,caps}}};
        auto gen=generate_semantic_graph({vs,ts,{}});need(bool(gen.graph),"canonical family");
        auto& g=*gen.graph;
        // A declared early-reader phase is not an actual provider proof.
        auto unsupported=variants;unsupported[0].reader_proof=ReaderProofMode::separate_provider_event;
        need(admit_variant(hw,ts[0],cap,unsupported)==VariantAdmission::unsupported_phase,"early reader metadata cannot authorize route");
        auto unavailable_reader=generate_logical_alternatives(g,hw,unsupported,{},{},0);
        need(unavailable_reader.status==LogicalStatus::no_baseline&&!unavailable_reader.baseline,"no fabricated reader fallback");
        need(admit_variant(hw,ts[0],cap,variants)==VariantAdmission::eligible,"terminal reader route retained");
        auto x=remove_redundant_publications(g,hw,variants);
        need(x.status==EdgeRewriteStatus::valid&&x.certificates.size()==2&&verify_edge_rewrite(g,x,hw,variants),"certified removal");
        need(x.candidate->edges.size()+2==g.edges.size(),"exact edge delta");
        need(x.candidate->nodes[fanin?1:2].dependencies.size()==1,"non-data dependency retained");
        auto limited=remove_redundant_publications(g,hw,variants,{},1);
        need(limited.certificates.size()==1&&limited.omitted==1,"bounded removal");
        auto zero=remove_redundant_publications(g,hw,variants,{},0);
        need(zero.certificates.empty()&&zero.omitted==2,"identity budget");
        auto bad=x;bad.certificates[0].witness.version.reset();
        need(!verify_edge_rewrite(g,bad,hw,variants),"forged witness");
        bad=x;bad.candidate->nodes[0].accesses[0].bytes=16;
        need(!verify_edge_rewrite(g,bad,hw,variants),"changed access");
        bad=x;bad.certificates.push_back(bad.certificates.front());
        need(!verify_edge_rewrite(g,bad,hw,variants),"duplicate removal");
        bad=x;bad.candidate->nodes[0].capabilities.clear();
        need(!verify_edge_rewrite(g,bad,hw,variants),"changed capability set");
        auto extra_cap=cap;extra_cap.device=999;extra_cap.implementation=99;extra_cap.kind=DeviceKind::cuda;
        auto with_unavailable=g.nodes;
        with_unavailable[0].capabilities.push_back(extra_cap);
        std::vector<TaskDeclaration> declared;
        for(const auto& n:with_unavailable)declared.push_back(n.declaration());
        auto unavailable=generate_semantic_graph({g.versions,declared,g.aliases});
        need(bool(unavailable.graph),"unavailable route declaration");
        auto preserved=remove_redundant_publications(*unavailable.graph,hw,variants);
        need(preserved.status==EdgeRewriteStatus::valid&&preserved.candidate->nodes[0].capabilities.size()==2&&preserved.certificates.size()==2,"preserve ineligible route declaration");
        auto narrowed=preserved;narrowed.candidate->nodes[0].capabilities.pop_back();
        need(!verify_edge_rewrite(*unavailable.graph,narrowed,hw,variants),"reject silent narrowing");
        auto forged=g;forged.edges.pop_back();
        need(remove_redundant_publications(forged,hw,variants).status==EdgeRewriteStatus::invalid_graph,"noncanonical");
        std::array<GroupMember,1> protected_member{{{x.certificates[0].removed.to,cap}}};
        RegisteredGroup reg{};reg.exact.members=protected_member;
        auto protected_result=remove_redundant_publications(g,hw,variants,std::span(&reg,1));
        need(protected_result.protected_edges&&verify_edge_rewrite(g,protected_result,hw,variants,std::span(&reg,1)),"protect exact group nodes");
        need(!verify_edge_rewrite(g,x,hw,variants,std::span(&reg,1)),"reject protected change");
        OptimizationInput inq{};inq.variants=variants;inq.replicas=loc;inq.queries=queries;inq.fallback=policy;
        auto result=optimize_frontier(g,hw,inq);
        need(result.registered.selected==0&&result.edge_plan&&result.edge_plan->status==PhysicalStatus::valid,"physical comparison");
        need(!result.select_edges&&result.edge_plan->plan.estimated_ns==result.registered.baseline.plan.estimated_ns,"no fictional cost benefit");
        need(result.baseline_path.valid&&result.edge_path.valid&&result.baseline_path.dependency_bound_ns==300&&result.edge_path.dependency_bound_ns==300,"exact dependency bound");
        need(result.baseline_path.critical_steps.size()==3&&result.baseline_path.priorities.front().remaining_ns==300,"critical priority");
        auto invalid=result.registered.baseline.plan;invalid.steps[0].predecessors.push_back(0);
        need(!analyze_critical_path(invalid).valid,"reject forward or self edge");
        invalid=result.registered.baseline.plan;invalid.steps[0].end_ns=invalid.steps[0].start_ns;
        need(!analyze_critical_path(invalid).valid,"reject zero duration");
        invalid=result.registered.baseline.plan;invalid.steps.back().predecessors.push_back(invalid.steps.back().predecessors.front());
        need(!analyze_critical_path(invalid).valid,"reject duplicate edge");
        auto k2=k;k2.pressure=2;
        auto q2=q;q2.key=k2;
        std::array<RouteCostQuery,3> next_queries{{{1,q2},{2,q2},{3,q2}}};
        std::array<ConservativeCost,1> next_policy{{{k2,1,2,CostWindowKind::route_service,100}}};
        std::array<WindowCostScope,2> windows{{{0,1,queries,{},{},{},policy},{1,2,next_queries,{},{},{},next_policy}}};
        auto window=choose_residency_window(g,hw,inq,windows);
        need(window.status==WindowSearchStatus::valid&&window.selected==0&&window.candidates.size()==2&&
             window.candidates[1].physical.status==PhysicalStatus::valid,"window no change on equal estimate");
        next_policy[0].upper_ns=50;
        window=choose_residency_window(g,hw,inq,windows);
        need(window.status==WindowSearchStatus::valid&&window.selected==1&&window.candidates[1].physical.request&&
             window.candidates[1].physical.request->execution_view().limits.epoch_tasks==1,"scoped window cost selects actual generated plan");
        auto fast=select_window_for_goal(window,{WindowObjective::estimated_latency});
        need(fast.status==WindowChoiceStatus::selected&&fast.index==1&&fast.eligible==2,"explicit latency goal");
        auto memory=select_window_for_goal(window,{WindowObjective::host_residence});
        need(memory.status==WindowChoiceStatus::selected&&memory.index==1,"explicit host residence goal");
        auto traffic=select_window_for_goal(window,{WindowObjective::transfer_bytes});
        need(traffic.status==WindowChoiceStatus::selected&&traffic.index==0,"traffic tie keeps baseline");
        auto impossible=select_window_for_goal(window,{WindowObjective::estimated_latency,1});
        need(impossible.status==WindowChoiceStatus::no_match&&!impossible.index&&!impossible.eligible,"no silent goal fallback");
        auto guarded=choose_residency_window(g,hw,inq,windows,WindowGrowthBudget{});
        need(guarded.status==WindowSearchStatus::valid&&guarded.selected==1&&!guarded.candidates[1].growth_rejected,"non-growing legal candidate retained");
        guarded=choose_residency_window(g,hw,inq,windows,WindowGrowthBudget{UINT64_MAX,UINT64_MAX,UINT64_MAX,UINT64_MAX,UINT64_MAX});
        need(guarded.selected==1&&!guarded.candidates[1].growth_rejected,"explicit allowance preserves selection");
        windows[1].queries=queries;
        need(choose_residency_window(g,hw,inq,windows).status==WindowSearchStatus::invalid,"reject crossed pressure query");
        windows[1].queries=next_queries;windows[1].fallback={};
        window=choose_residency_window(g,hw,inq,windows);
        need(window.selected==0&&window.candidates[1].physical.status!=PhysicalStatus::valid,"unknown window retains baseline");
        need(select_window_for_goal(window,{WindowObjective::estimated_latency}).index==0,"unknown cost not chosen by goal");
        windows[0].fallback={};
        need(choose_residency_window(g,hw,inq,windows).status==WindowSearchStatus::no_baseline,"missing baseline fails closed");
        windows[0].fallback=policy;windows[1].epoch_tasks=0;
        need(choose_residency_window(g,hw,inq,windows).status==WindowSearchStatus::invalid,"duplicate window");
        inq.fallback={};auto unknown=optimize_frontier(g,hw,inq);
        need(!unknown.registered.selected&&!unknown.select_edges,"unknown cost not selected");
    }
    b[0].data=mid;
    std::array<TaskDeclaration,3> ts{{{{1,10,0,0,{},a,4},10,caps},{{2,10,0,0,committed,b,4},10,caps},{{3,10,0,0,{},d,4},10,caps}}};
    auto gen=generate_semantic_graph({vs,ts,{}});
    need(bool(gen.graph),"committed dependency graph");
    need(remove_redundant_publications(*gen.graph,hw,variants).certificates.empty(),"never remove committed phase");
    need(remove_redundant_publications(*gen.graph,hw,variants,{},257).status==EdgeRewriteStatus::bounds,"hard budget");
    need(optimization_registry().size()==9&&!optimization_registry()[4].implemented,"unsupported explicit");
    std::cout<<"optimization: "<<checks<<" checks, two neutral graph families, synthetic planning only\n";
}

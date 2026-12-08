#include "hetero/physical_graph.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void need(bool b,const char* why){++checks;if(!b)throw std::runtime_error(why);}}
int main(){
    // Synthetic planning fixture. No physical GPU or measured cost claim.
    HostSnapshot h{};h.generation=1;h.lanes={{0,0,0},{1,0,1}};
    h.available_bytes=1024*1024;h.memory_available_known=true;
    ResourceProfile p{};p.snapshot=1;p.cpu_ids={0,1};p.physical_cores=2;p.gpu_admitted=true;
    p.admitted[Resource::cpu_lanes]=2;p.admitted[Resource::host_bytes]=65536;p.admitted[Resource::device_bytes]=65536;
    p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=8;
    std::array<HardwareDevice,2> devices{{{1,1,DeviceKind::cpu,true,2,{}},{2,2,DeviceKind::cuda,true,2,{}}}};
    std::array<HardwareStorage,2> stores{{{1,Location::host,65536,64},{2,Location::device,65536,64}}};
    HardwareProfileView hw{7,h,p,devices,stores,{}};
    Credits cpu{},gpu{};cpu[Resource::cpu_lanes]=1;
    cpu[Resource::task_slots]=cpu[Resource::event_slots]=gpu[Resource::task_slots]=gpu[Resource::event_slots]=1;
    Capability c{10,11,10,1,DeviceKind::cpu,1,32,false,false,false,cpu};
    Capability d{10,12,10,2,DeviceKind::cuda,1,32,false,false,false,gpu};
    std::array<Capability,2> caps{c,d};std::array<RegisteredVariant,2> registry{{{c,{},ReaderProofMode::terminal},{d,{},ReaderProofMode::terminal}}};
    DataVersion in{1,1,1},mid{1,2,1},out{1,3,1};
    std::array<DeclaredVersion,3> vs{{{in,32,VersionOrigin::external,false,false},{mid,32,VersionOrigin::produced,false,true},{out,32,VersionOrigin::produced,true,false}}};
    std::array<DataAccess,2> a{{{in,0,32,false},{mid,0,32,true}}},b{{{in,0,32,false},{out,0,32,true}}};
    std::array<TaskDeclaration,2> ts{{{{1,10,0,0,{},a,32},10,caps},{{2,10,0,0,{},b,32},10,caps}}};
    auto g=generate_semantic_graph({vs,ts,{}});need(bool(g.graph),"graph");
    auto key=[&](Capability v){CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=7;k.toolchain=k.driver=k.provider=1;
        k.operation=v.operation;k.implementation=v.implementation;k.equivalence=v.equivalence;k.device=v.device;
        k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;
        k.work_units=32;k.batch=1;k.workers=v.device==1?1:0;k.slots=v.device==2?1:0;k.link=0;k.bytes=0;return k;};
    auto ck=key(c),dk=key(d);
    std::array<RouteCostQuery,4> q{{{1,{ck,1,1,1,CostWindowKind::route_service}},{1,{dk,1,1,1,CostWindowKind::route_service}},
        {2,{ck,1,1,1,CostWindowKind::route_service}},{2,{dk,1,1,1,CostWindowKind::route_service}}}};
    std::array<ConservativeCost,2> policy{{{ck,1,100,CostWindowKind::route_service,1000},{dk,1,200,CostWindowKind::route_service,100}}};
    std::array<InitialReplica,2> loc{{{in,1},{in,2}}};
    auto run=[&](){return lower_resident_baseline(*g.graph,hw,registry,loc,q,{},policy);};
    auto fast=run();need(fast.status==PhysicalStatus::valid&&fast.plan.steps.size()==2,"generated GPU plan");
    need(fast.plan.steps[0].device==2&&fast.plan.steps[1].device==2&&fast.plan.estimated_ns==100,"cost drives GPU");
    need(fast.routes[1].selected&&fast.routes[1].cost.policy==200&&fast.routes[1].cost.planner.kind==CostKind::conservative,"selected provenance");
    need(!fast.plan.retirements.empty()&&fast.plan.retirements.front().version==mid&&!fast.plan.retirements.front().after.empty(),"retirement proof obligations");
    policy[1].upper_ns=2000;auto slow=run();need(slow.status==PhysicalStatus::valid&&slow.plan.steps[0].device==1&&slow.plan.steps[1].device==1,"changed cost changes route");
    p.gpu_admitted=false;
    auto host=lower_resident_baseline(*g.graph,hw,registry,std::span(loc).first(1),q,{},policy);
    need(host.status==PhysicalStatus::valid&&host.plan.steps[0].device==1&&host.plan.steps[1].device==1,"same graph CPU only");
    p.gpu_admitted=true;policy[1].upper_ns=100;
    auto mixed=run();need(mixed.status==PhysicalStatus::valid,"GPU admitted");
    auto unknown=lower_resident_baseline(*g.graph,hw,registry,loc,q,{},{});
    need(unknown.status==PhysicalStatus::no_cost&&unknown.plan.steps.empty(),"unknown is not free");
    need(unknown.routes[0].decision==RouteDecision::unresolved,"unknown trace");
    auto missing=lower_resident_baseline(*g.graph,hw,registry,loc,std::span(q).first(2),{},policy);
    need(missing.status==PhysicalStatus::no_cost&&missing.rejected_task==2,"missing task query");
    std::array<RouteCostQuery,5> dup{q[0],q[1],q[2],q[3],q[1]};
    auto amb=lower_resident_baseline(*g.graph,hw,registry,loc,dup,{},policy);
    need(amb.status==PhysicalStatus::valid&&amb.routes[1].decision==RouteDecision::ambiguous_query&&!amb.routes[1].selected,"ambiguous excluded");
    auto no_link=lower_resident_baseline(*g.graph,hw,registry,std::span(loc).first(1),q,{},std::span(policy).subspan(1));
    need(no_link.status==PhysicalStatus::planner_rejected&&no_link.plan.steps.empty(),"missing residence requires unsupported transfer");
    auto bad=loc;bad[1].version=mid;need(lower_resident_baseline(*g.graph,hw,registry,bad,q,{},policy).status==PhysicalStatus::invalid_input,"produced replica rejected");
    hw.hardware_identity=8;need(run().status==PhysicalStatus::no_cost,"stale hardware cost");hw.hardware_identity=7;
    auto forged=*g.graph;forged.topological_order.clear();need(lower_resident_baseline(forged,hw,registry,loc,q,{},policy).status==PhysicalStatus::no_baseline,"forged graph");
    PlanLimits lim{};lim.attempts=1;auto limited=lower_resident_baseline(*g.graph,hw,registry,loc,q,{},policy,lim);
    need(limited.status==PhysicalStatus::planner_rejected&&limited.plan.status==PlanStatus::budget_exhausted,"planner budget");
    // Same declared tasks, input only on host. Both consumers reuse
    // one explicit H2D replica when the GPU is selected.
    std::array<HardwareDevice,3> with_dma{{devices[0],devices[1],{3,0,DeviceKind::dma,true,1,{}}}};
    std::array<HardwareLink,2> links{{{41,1,2,3,1,1},{42,2,1,3,1,1}}};
    hw.devices=with_dma;hw.links=links;
    auto tk=dk;tk.subject=CostSubject::transfer;tk.device=3;tk.link=41;tk.bytes=32;tk.work_units=1;
    std::array<TransferCostQuery,1> tq{{{41,32,{tk,1,1,1,CostWindowKind::transfer_host}}}};
    std::array<ConservativeCost,3> all{{policy[0],policy[1],{tk,1,300,CostWindowKind::transfer_host,50}}};
    auto xfer=[&](){return lower_baseline(*g.graph,hw,registry,std::span(loc).first(1),q,tq,{},all);};
    auto cheap=xfer();need(cheap.status==PhysicalStatus::valid&&cheap.plan.steps.size()==3,"explicit copy with reused replica");
    need(cheap.plan.steps[0].kind==StepKind::transfer&&cheap.plan.steps[0].bytes==32&&cheap.plan.steps[0].end_ns==50,"exact transfer duration");
    need(cheap.plan.steps[1].device==2&&cheap.plan.steps[2].device==2&&cheap.plan.estimated_ns==150,"transfer and GPU makespan");
    for(size_t i=1;i<3;++i)need(cheap.plan.steps[i].predecessors==std::vector<size_t>{0},"copy dependency");
    need(cheap.transfers[0].selected&&cheap.transfers[0].cost.policy==300&&!cheap.transfers[1].selected,"transfer provenance");
    all[2].upper_ns=5000;auto expensive=xfer();
    need(expensive.status==PhysicalStatus::valid&&expensive.plan.steps.size()==2&&expensive.plan.steps[0].device==1,"copy cost changes placement");
    all[2].upper_ns=50;
    tq[0].query.window_kind=CostWindowKind::transfer_event;auto event=xfer();
    need(event.status==PhysicalStatus::valid&&event.plan.steps.size()==2&&event.transfers[0].decision==RouteDecision::unresolved,"event not host duration");
    tq[0].query.window_kind=CostWindowKind::transfer_host;
    tq[0].query.key.bytes=64;auto wrong=xfer();need(wrong.status==PhysicalStatus::valid&&wrong.plan.steps.size()==2,"wrong extent excluded");tq[0].query.key.bytes=32;
    std::array<TransferCostQuery,2> dup_copy{tq[0],tq[0]};
    auto duplicate_copy=lower_baseline(*g.graph,hw,registry,std::span(loc).first(1),q,dup_copy,{},all);
    need(duplicate_copy.status==PhysicalStatus::valid&&duplicate_copy.transfers[0].decision==RouteDecision::ambiguous_query,"duplicate price excluded");
    // Planner seam preserves prior rate-based callers, rejects ambiguous
    // exact and rate pricing on the same route.
    std::array<PlanStorage,2> ps{{{1,Location::host,65536},{2,Location::device,65536}}};
    std::array<PlanDevice,2> pd{{{2,DeviceKind::cuda,2,2},{3,DeviceKind::dma,1,1}}};
    std::array<Id,1> src{1};std::array<PlanData,2> pv{{{in,32,src,false},{mid,32,{},true}}};
    std::array<Variant,1> gv{{{d,{100,CostKind::conservative}}}};
    std::array<PlanTask,1> pt{{{ts[0].semantic,10,gv,{}}}};
    std::array<PlanLink,2> pl{{{1,2,3,0,0,CostKind::conservative,32,50},{1,2,3,0,0,CostKind::conservative,64,80}}};
    auto exact=generate_plan({p,0,pd,ps,pv,pl,pt,{}});need(exact.status==PlanStatus::ok&&exact.estimated_ns==150,"exact extent lookup");
    pl[0].exact_bytes=16;need(generate_plan({p,0,pd,ps,pv,pl,pt,{}}).status==PlanStatus::no_legal_plan,"no interpolation");
    pl[0]={1,2,3,1,0,CostKind::conservative};
    need(generate_plan({p,0,pd,ps,pv,pl,pt,{}}).status==PlanStatus::invalid,"mixed price model rejected");
    // Mixed graph with a genuine ordered commit domain: no caller picks
    // a physical route; operation-specific applicable costs do.
    ts[0].semantic.commit_domain=50;ts[0].semantic.sequence=1;
    ts[1].semantic.commit_domain=50;ts[1].semantic.sequence=2;
    auto cg=generate_semantic_graph({vs,ts,{}});need(bool(cg.graph),"commit graph");
    Capability cc{90,91,92,1,DeviceKind::cpu,1,32,false,false,false,cpu};
    std::array<RegisteredVariant,3> reg3{registry[0],registry[1],RegisteredVariant{cc,{},ReaderProofMode::terminal}};
    std::array<RegisteredCommit,1> callbacks{{{50,cc}}};
    auto commit_key=key(cc);
    auto second_cpu=ck;second_cpu.shape=3;
    auto second_gpu=dk;second_gpu.shape=3;
    auto reverse=tk;reverse.link=42;
    std::array<RouteCostQuery,4> mq=q;
    mq[2].query.key=second_cpu;mq[3].query.key=second_gpu;
    std::array<CommitCostQuery,2> cq{{{1,{commit_key,1,1,1,CostWindowKind::route_service}},
        {2,{commit_key,1,1,1,CostWindowKind::route_service}}}};
    std::array<TransferCostQuery,2> both{{tq[0],{42,32,{reverse,1,1,1,CostWindowKind::transfer_host}}}};
    std::array<ConservativeCost,7> costs{{all[0],all[1],all[2],
        {reverse,1,301,CostWindowKind::transfer_host,70},
        {second_cpu,1,400,CostWindowKind::route_service,100},
        {second_gpu,1,401,CostWindowKind::route_service,5000},
        {commit_key,1,500,CostWindowKind::route_service,25}}};
    auto ordered=[&](){return lower_baseline_with_commits(*cg.graph,hw,reg3,std::span(loc).first(1),mq,both,callbacks,cq,{},costs);};
    auto m=ordered();need(m.status==PhysicalStatus::valid&&m.plan.steps.size()==6,"mixed ordered plan");
    need(m.plan.steps[0].kind==StepKind::transfer&&m.plan.steps[1].kind==StepKind::compute&&m.plan.steps[1].device==2,"GPU from host");
    need(m.plan.steps[2].kind==StepKind::transfer&&m.plan.steps[2].from==2&&m.plan.steps[2].to==1&&m.plan.steps[2].version==mid,"D2H before commit");
    need(m.plan.steps[3].kind==StepKind::commit&&m.plan.steps[3].predecessors==std::vector<size_t>({1,2}),"commit waits host data");
    need(m.plan.steps[4].kind==StepKind::compute&&m.plan.steps[4].device==1&&m.plan.steps[4].predecessors.empty(),"independent compute not commit-serialized");
    need(m.plan.steps[5].kind==StepKind::commit&&m.plan.steps[5].predecessors==std::vector<size_t>({3,4}),"ordered commits");
    need(m.commits.size()==2&&m.commits[0].selected&&m.commits[1].cost.policy==500,"commit provenance");
    need(m.transfers[0].selected&&m.transfers[1].selected,"both directions selected");
    bool retires_after=false;for(auto& retirement:m.plan.retirements)if(retirement.version==mid)
        retires_after|=std::find(retirement.after.begin(),retirement.after.end(),3)!=retirement.after.end();
    need(retires_after,"commit included in retirement proof");
    auto no_commit=lower_baseline(*cg.graph,hw,reg3,std::span(loc).first(1),mq,both,{},costs);
    need(no_commit.status==PhysicalStatus::unsupported_commit,"unregistered commit rejected");
    cq[0].query.key.implementation=999;need(ordered().status==PhysicalStatus::no_cost,"wrong callback cost");cq[0].query.key=commit_key;
    callbacks[0].capability.resources[Resource::host_bytes]=8;
    need(ordered().status==PhysicalStatus::unsupported_commit,"no undercharging commit");
    callbacks[0].capability=cc;
    costs[3].upper_ns=10000;auto high=ordered();
    need(high.status==PhysicalStatus::valid&&high.plan.steps[0].kind==StepKind::compute&&high.plan.steps[0].device==1,"D2H and commit cost affect placement");
    std::cout<<"physical baseline: "<<checks<<" checks, scoped cost and placement, no physical execution\n";
}

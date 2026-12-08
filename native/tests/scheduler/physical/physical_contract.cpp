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
    std::cout<<"physical resident baseline: "<<checks<<" checks, scoped cost and placement, no physical execution\n";
}

#include "hetero/cost_model.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void need(bool ok,const char* why){++checks;if(!ok)throw std::runtime_error(why);}}
int main(){
    using S=CostResolution;
    CostEvidenceKey k{};k.subject=CostSubject::compute;
    k.hardware=k.toolchain=k.driver=k.provider=k.implementation=k.equivalence=k.operation=k.device=1;
    k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;
    k.work_units=32;k.batch=8;k.workers=4;k.slots=0;k.link=0;k.bytes=0;
    CostQuery q{k,1,2,3,CostWindowKind::route_service};
    ScopedCostRecord a{{k,4,5,1000,2,200},2,1,3,CostCurrentness::qualified,CostWindowKind::route_service,CostUse::calibration};
    std::array<ScopedCostRecord,1> records{a};
    auto get=[&](){return resolve_cost(q,records);};
    auto v=get();need(v.status==S::measured&&v.planner.kind==CostKind::measured&&v.planner.ns==1200&&v.center_ns==1000&&v.lower_ns==800&&v.receipt==4&&v.window==5,"measured upper range and provenance");
    records[0].currentness=CostCurrentness::historical;need(get().status==S::unknown,"historical is not current");
    ConservativeCost f{k,1,9,CostWindowKind::route_service,1600};
    auto fallback=resolve_cost(q,records,std::span(&f,1));need(fallback.status==S::conservative&&fallback.planner.ns==1600&&fallback.policy==9,"explicit conservative policy");
    records[0]=a;records[0].currentness=CostCurrentness::invalid;need(get().status==S::unknown,"invalid excluded");
    records[0]=a;records[0].evidence.uncertainty_ns.reset();need(get().status==S::invalid,"missing uncertainty");
    records[0]=a;records[0].evidence.samples=1;need(get().status==S::invalid,"one observation");
    records[0]=a;records[0].evidence.uncertainty_ns=1000;need(get().status==S::invalid,"nonpositive lower");
    records[0]=a;records[0].evidence.duration_ns=UINT64_MAX;need(get().status==S::invalid,"overflow");
    records[0]=a;records[0].evidence.receipt=0;need(get().status==S::invalid,"missing receipt");
    records[0]=a;q.key.shape=2;need(get().status==S::unknown,"shape mismatch");q.key=k;
    q.key.batch=24;need(get().status==S::unknown,"batch mismatch");q.key=k;
    q.key.pressure=2;need(get().status==S::unknown,"pressure mismatch");q.key=k;
    q.key.residency=2;need(get().status==S::unknown,"residency mismatch");q.key=k;
    q.key.provider=2;need(get().status==S::unknown,"provider mismatch");q.key=k;
    q.snapshot=2;need(get().status==S::unknown,"snapshot mismatch");q.snapshot=1;
    q.qualification=3;need(get().status==S::unknown,"qualification mismatch");q.qualification=2;
    q.calibration_dataset=4;need(get().status==S::unknown,"dataset mismatch");q.calibration_dataset=3;
    q.key.bytes.reset();need(get().status==S::invalid,"unknown dimension");q.key=k;
    q.window_kind=CostWindowKind::transfer_event;need(get().status==S::invalid,"window mismatch");q.window_kind=CostWindowKind::route_service;
    auto b=a;b.use=CostUse::holdout;b.dataset=6;b.evidence.receipt=7;b.evidence.window=8;
    need(independent_holdout(a,b),"distinct declared holdout provenance");
    records[0]=b;need(get().status==S::unknown,"holdout not used for ranking");
    b.dataset=a.dataset;need(!independent_holdout(a,b),"same dataset");
    b.dataset=6;b.evidence.window=a.evidence.window;need(!independent_holdout(a,b),"same window");
    b.evidence.window=8;b.evidence.scope.pressure=3;need(!independent_holdout(a,b),"mismatched holdout");
    std::array<ScopedCostRecord,2> duplicate{a,a};need(resolve_cost(q,duplicate).status==S::ambiguous,"ambiguous measurement");
    std::array<ConservativeCost,2> policies{f,f};need(resolve_cost(q,{},policies).status==S::ambiguous,"ambiguous policy");
    f.upper_ns=0;need(resolve_cost(q,{},std::span(&f,1)).status==S::invalid,"zero fallback");
    need(resolve_cost(q,{}).planner.kind==CostKind::unknown,"no implicit zero cost");
    auto transfer=k;transfer.subject=CostSubject::transfer;transfer.link=1;transfer.bytes=65536;
    q.key=transfer;q.window_kind=CostWindowKind::transfer_host;
    records[0]=a;records[0].evidence.scope=transfer;records[0].window_kind=CostWindowKind::transfer_event;
    need(get().status==S::unknown,"event not host latency");
    records[0].window_kind=CostWindowKind::transfer_host;need(get().status==S::measured,"exact transfer window");
    // Current exact registry/profile seam; fixtures are synthetic, never
    // a claim that the historical M66b/M67/M68b records qualify.
    HostSnapshot host{};host.generation=1;host.lanes={{0,0,0}};
    host.available_bytes=1024*1024;host.memory_available_known=true;
    ResourceProfile p{};p.snapshot=1;p.cpu_ids={0};p.physical_cores=1;p.gpu_admitted=true;
    p.admitted[Resource::cpu_lanes]=1;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=8;
    p.admitted[Resource::host_bytes]=65536;p.admitted[Resource::device_bytes]=65536;
    std::array<HardwareDevice,3> hd{{{1,1,DeviceKind::cpu,true,1,{}},{2,2,DeviceKind::cuda,true,1,{}},{3,0,DeviceKind::dma,true,1,{}}}};
    std::array<HardwareStorage,2> hs{{{1,Location::host,65536,64},{2,Location::device,65536,64}}};
    std::array<HardwareLink,1> links{{{1,1,2,3,1,1}}};
    HardwareProfileView hw{1,host,p,hd,hs,links};
    Credits charge{};charge[Resource::cpu_lanes]=charge[Resource::task_slots]=charge[Resource::event_slots]=1;
    Capability cap{1,1,1,1,DeviceKind::cpu,1,64,false,false,false,charge};
    std::array<Capability,1> caps{cap};
    std::array<RegisteredVariant,1> reg{{{cap,{},ReaderProofMode::terminal}}};
    std::array<DataAccess,1> access{{{{1,1,1},0,32,true}}};
    TaskDeclaration task{{1,1,0,0,{},access,32},1,caps};
    q={k,1,2,3,CostWindowKind::route_service};records[0]=a;
    auto bound=[&](){return resolve_compute_cost(q,hw,task,cap,reg,records);};
    need(bound().status==S::measured,"exact registered compute");
    hw.hardware_identity=2;need(bound().status==S::unknown,"live hardware mismatch");hw.hardware_identity=1;
    q.snapshot=2;need(bound().status==S::unknown,"live snapshot mismatch");q.snapshot=1;
    task.semantic.work_items=16;need(bound().status==S::unknown,"aggregate measurement cannot price smaller work");task.semantic.work_items=32;
    q.key.implementation=2;need(bound().status==S::unknown,"live implementation mismatch");q.key=k;
    reg[0].reader_proof=ReaderProofMode::separate_provider_event;need(bound().status==S::unknown,"unsupported live proof mode");reg[0].reader_proof=ReaderProofMode::terminal;
    records[0].currentness=CostCurrentness::historical;need(bound().status==S::unknown,"no historical promotion");records[0]=a;
    q.key.subject=CostSubject::transfer;q.key.link=1;q.key.bytes=65536;q.key.device=3;q.key.work_units=1;
    q.window_kind=CostWindowKind::transfer_host;records[0].evidence.scope=q.key;records[0].window_kind=q.window_kind;
    auto copy=[&](){return resolve_transfer_cost(q,hw,1,65536,records);};
    need(copy().status==S::measured,"exact single host-observed transfer");
    q.key.work_units=8;records[0].evidence.scope=q.key;need(copy().status==S::unknown,"block not single copy");
    q.key.work_units=1;records[0].evidence.scope=q.key;q.window_kind=CostWindowKind::transfer_event;records[0].window_kind=q.window_kind;
    need(copy().status==S::unknown,"event not host cost");
    q.window_kind=CostWindowKind::transfer_host;records[0].window_kind=q.window_kind;
    p.gpu_admitted=false;need(copy().status==S::unknown,"unadmitted link");p.gpu_admitted=true;
    q.key.device=2;records[0].evidence.scope=q.key;need(copy().status==S::unknown,"engine mismatch");
    q.key=k;q.key.subject=CostSubject::control;q.window_kind=CostWindowKind::owner_cpu;
    records[0]=a;records[0].evidence.scope=q.key;records[0].window_kind=q.window_kind;
    auto ctx=resolve_context_cost(q,hw,records);
    need(ctx.status==S::measured&&ctx.planner.kind==CostKind::unknown&&ctx.center_ns==1000&&ctx.receipt==4,"control diagnostic not operation cost");
    q.key.subject=CostSubject::contention;q.window_kind=CostWindowKind::whole_graph;
    records[0].evidence.scope=q.key;records[0].window_kind=q.window_kind;
    ctx=resolve_context_cost(q,hw,records);
    need(ctx.status==S::measured&&ctx.planner.kind==CostKind::unknown,"contention diagnostic not operation cost");
    std::cout<<"cost scope: "<<checks<<" checks, measured/conservative/unknown separated\n";
}

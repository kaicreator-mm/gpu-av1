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
    std::cout<<"cost scope: "<<checks<<" checks, measured/conservative/unknown separated\n";
}

// Reuse the exact accepted E01 backend witness, not a second provider.
#define main accepted_e01_witness_main
#include "../../heterogeneous/generated_execution_real.cpp"
#undef main
#include "hetero/future_feedback.hpp"
namespace {
template<class T> void field(std::ostream& out,const T& v){
    if constexpr(requires{v.has_value();}){if(v)out<<uint64_t(*v);else out<<"null";}
    else out<<uint64_t(v);
}
void key_json(std::ostream& out,const hetero::CostEvidenceKey& k){
    out<<"{";
    bool first=true;
    auto put=[&](const char* name,const auto& v){if(!first)out<<",";first=false;out<<"\""<<name<<"\":";field(out,v);};
    put("subject",k.subject);put("hardware",k.hardware);put("toolchain",k.toolchain);put("driver",k.driver);
    put("provider",k.provider);put("operation",k.operation);put("implementation",k.implementation);put("equivalence",k.equivalence);
    put("device",k.device);put("shape",k.shape);put("precision",k.precision);put("layout",k.layout);
    put("residency",k.residency);put("pressure",k.pressure);put("protocol",k.protocol);
    put("work_units",k.work_units);put("batch",k.batch);put("workers",k.workers);put("slots",k.slots);
    put("link",k.link);put("bytes",k.bytes);out<<"}";
}
struct RunAudit {uint64_t digest{},gpu{},cpu{},h2d{},d2h{};bool done{};};
struct AuditedBackend final:hetero::DevicePlanBackend{
    Backend backend;
    RunAudit& audit;
    AuditedBackend(const hetero::PhysicalResult& p,RunAudit& a):backend(true,false,true),audit(a){
        backend.expected_plan=&p.plan;backend.expected_commits=&p.commits;
        for(const auto& s:p.plan.steps)if(s.kind==hetero::StepKind::compute){audit.gpu+=s.device==2;audit.cpu+=s.device==1;}
    }
    hetero::DeviceWork describe(const hetero::PlanStep& s)override{return backend.describe(s);}
    hetero::Credits prepare(const hetero::PlanRequest& r,const hetero::ExecutionPlan& p)override{return backend.prepare(r,p);}
    std::vector<hetero::ReplicaSlot> replica_slots()const override{return backend.replica_slots();}
    bool available(const hetero::PlanStep& s)const override{return backend.available(s);}
    std::unique_ptr<hetero::CompletionEvent> submit(const hetero::PlanStep& s,const hetero::Operation& o,std::span<const hetero::DataAccess> a)override{return backend.submit(s,o,a);}
    std::optional<uint64_t> cpu_epoch()const override{return backend.cpu_epoch();}
    void wait_cpu(uint64_t e)override{backend.wait_cpu(e);}
    void retire(hetero::ReplicaKey k)override{backend.retire(k);}
    bool abort()noexcept override{return backend.abort();}
    void finish()override{
        backend.finish();need(backend.destroyed&&backend.commits==groups,"actual teardown and commits");
        uint64_t digest=1469598103934665603ULL;
        for(size_t g=0;g<groups;++g){
            uint64_t want=1469598103934665603ULL;
            for(size_t j=0;j<n;++j)want=(want^oracle(input(g,j),true))*1099511628211ULL;
            need(backend.digests[g]==want,"independent reduction oracle");digest=(digest^want)*1099511628211ULL;
        }
        audit.digest=digest;audit.h2d=backend.h2d;audit.d2h=backend.d2h;audit.done=true;
    }
};
}
int main(int argc,char** argv){try{
    using namespace hetero;
    need(argc==4,"future_mixed_real calibration.yuv evaluation.yuv raw.jsonl");
    std::ofstream raw(argv[3]);need(bool(raw),"raw evidence open");
    const bool gpu=true,reduction=true,boundary=false;
    uint32_t gpu_lanes=1,dma_lanes=1;size_t window=12;
    auto before=discover_host(1);HostPolicy h{};
    h.reserve_bytes=8ULL*1024*1024*1024;h.ceilings[Resource::cpu_lanes]=1;
    h.ceilings[Resource::host_bytes]=host_limit;h.ceilings[Resource::task_slots]=8;h.ceilings[Resource::event_slots]=8;
    auto profile=admit_host(before,h);need(profile.cpu_ids.size()==1&&profile.admitted[Resource::host_bytes]>=control_bytes+48*1024*1024,"host capacity");
    profile.gpu_admitted=gpu;profile.admitted[Resource::device_bytes]=gpu?32*1024*1024:0;
    profile.admitted[Resource::pinned_bytes]=gpu?48*1024*1024:0;
    profile.admitted[Resource::task_slots]=profile.admitted[Resource::event_slots]=1+gpu_lanes+dma_lanes;
    std::array<HardwareStorage,2> storage{{{1,gpu?Location::pinned:Location::host,32*1024*1024,4},{2,Location::device,24*1024*1024,4}}};
    std::array<HardwareDevice,3> dev{{{1,1,DeviceKind::cpu,true,1,{}},{2,2,DeviceKind::cuda,gpu,gpu_lanes,{}},{3,0,DeviceKind::dma,gpu,dma_lanes,{}}}};
    std::array<HardwareLink,2> links{{{41,1,2,3,4,4},{42,2,1,3,4,4}}};
    HardwareProfileView hw{7,before,profile,dev,storage,links};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Credits d{};d[Resource::task_slots]=d[Resource::event_slots]=1;
    std::array<Capability,2> caps{{{1,1,1,1,DeviceKind::cpu,1,n,false,false,false,c},{1,2,1,2,DeviceKind::cuda,1,n,false,false,false,d}}};
    Capability callback{boundary?Id(5):Id(2),boundary?Id(5):Id(3),boundary?Id(5):Id(2),1,DeviceKind::cpu,1,n,false,false,false,c};
    Capability verifier{4,4,4,1,DeviceKind::cpu,1,n,false,false,false,c};
    Capability reducer{6,6,6,1,DeviceKind::cpu,1,n,false,false,false,c};
    std::array<RegisteredVariant,5> registry{{{caps[0],{},ReaderProofMode::terminal},{caps[1],{},ReaderProofMode::terminal},{callback,{},ReaderProofMode::terminal},{verifier,{},ReaderProofMode::terminal},{reducer,{},ReaderProofMode::terminal}}};
    auto key=[&](Capability cap){CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=7;k.toolchain=k.driver=k.provider=1;
        k.operation=cap.operation;k.implementation=cap.implementation;k.equivalence=cap.equivalence;k.device=cap.device;
        k.shape=k.precision=k.layout=k.residency=k.pressure=Id(1000+100*gpu_lanes+10*dma_lanes+window/12);k.protocol=reduction?2:1;k.work_units=n;k.batch=1;k.workers=cap.device==1?1:0;k.slots=cap.device==2?gpu_lanes:0;k.link=0;k.bytes=0;return k;};
    const auto ck=key(caps[0]),dk=key(caps[1]),cc=key(callback),vk=key(verifier),rk=key(reducer);
    auto up=dk;up.subject=CostSubject::transfer;up.device=3;up.link=41;up.bytes=bytes;up.work_units=1;up.slots=dma_lanes;
    auto down=up;down.link=42;
    auto query=[&](CostEvidenceKey k,CostWindowKind kind){return CostQuery{k,profile.snapshot,11,12,kind};};
    // Explicit test-only policy, not a qualified current performance model.
    // Uniform by implementation for every task, no stage-specific route.
    std::array<ConservativeCost,5> policies{{
        {ck,profile.snapshot,101,CostWindowKind::route_service,220000},
        {dk,profile.snapshot,102,CostWindowKind::route_service,100000},
        {cc,profile.snapshot,103,CostWindowKind::route_service,100000},
        {up,profile.snapshot,104,CostWindowKind::transfer_host,100000},
        {down,profile.snapshot,105,CostWindowKind::transfer_host,100000}}};
    std::vector<ConservativeCost> experimental(policies.begin(),policies.end());
    if(reduction)experimental.push_back({rk,profile.snapshot,406,CostWindowKind::route_service,100000});
    std::array<TransferCostQuery,2> copies{{{41,bytes,query(up,CostWindowKind::transfer_host)},{42,bytes,query(down,CostWindowKind::transfer_host)}}};
    std::vector<DeclaredVersion> versions;std::vector<TaskDeclaration> tasks;
    std::vector<InitialReplica> replicas;std::vector<RouteCostQuery> queries;
    std::vector<RegisteredCommit> commits;std::vector<CommitCostQuery> commit_queries;
    std::array<std::array<DataAccess,2>,groups*stages> access{};
    std::array<DataAccess,groups> verify_access{};
    std::array<std::array<DataAccess,3>,groups> reduce_access{};
    for(size_t g=0;g<groups;++g){
        DataVersion initial{1,g+1,1};versions.push_back({initial,bytes,VersionOrigin::external,false,true});replicas.push_back({initial,1});
        for(size_t stage=0;stage<stages;++stage){
            size_t i=g*stages+stage;DataVersion in{1,g+1,stage+1},out{1,g+1,stage+2};
            versions.push_back({out,bytes,VersionOrigin::produced,false,true});
            if(reduction&&stage==1)in.version=1;
            if(reduction&&stage==2)in.version=2;
            access[i]={DataAccess{in,0,bytes,false},DataAccess{out,0,bytes,true}};
            const bool last=stage==stages-1&&!boundary;
            if(reduction&&last){
                reduce_access[g]={DataAccess{{1,g+1,3},0,bytes,false},DataAccess{{1,g+1,4},0,bytes,false},DataAccess{out,0,bytes,true}};
                tasks.push_back({{i+1,6,50,g+1,{},reduce_access[g],n},6,std::span(&reducer,1)});
                queries.push_back({i+1,query(rk,CostWindowKind::route_service)});
            }else{
                tasks.push_back({{i+1,1,last?Id(50):0,last?Id(g+1):0,{},access[i],n},1,caps});
                queries.push_back({i+1,query(ck,CostWindowKind::route_service)});
                queries.push_back({i+1,query(dk,CostWindowKind::route_service)});
            }
            if(last)commit_queries.push_back({i+1,query(cc,CostWindowKind::route_service)});
        }
    }
    if(boundary)for(size_t g=0;g<groups;++g){
        Id id=groups*stages+g+1;
        verify_access[g]={{1,g+1,stages+1},0,bytes,false};
        tasks.push_back({{id,verifier.operation,50,g+1,{},std::span(&verify_access[g],1),n},verifier.equivalence,std::span(&verifier,1)});
        queries.push_back({id,query(vk,CostWindowKind::route_service)});
        commit_queries.push_back({id,query(cc,CostWindowKind::route_service)});
    }
    commits.push_back({50,callback});
    PlanLimits limits{};limits.epoch_tasks=window;
    auto graph=generate_semantic_graph({versions,tasks,{}});need(bool(graph.graph),"semantic graph");

    auto queries24=queries;auto copies24=copies;auto commits24=commit_queries;auto prices24=experimental;
    auto next_pressure=Id(1112);
    for(auto& q:queries24)q.query.key.pressure=next_pressure;
    for(auto& q:copies24)q.query.key.pressure=next_pressure;
    for(auto& q:commits24)q.query.key.pressure=next_pressure;
    for(auto& q:prices24){q.key.pressure=next_pressure;q.policy+=1000;}
    FuturePolicy base{1111,1,12,queries,copies,commit_queries,{},experimental};
    FuturePolicy alt{1112,1,24,queries24,copies24,commits24,{},prices24};
    FutureInput iq{registry,replicas,commits,limits,control_bytes};
    FutureFeedbackSession session(3,15);
    FutureFeedbackSession* active_session=&session;
    auto read=[&](const char* file){
        std::ifstream in(file,std::ios::binary);in.read(reinterpret_cast<char*>(media.data()),media.size()*sizeof(uint32_t));need(bool(in),"actual input");
    };
    size_t runs=0,proofs=0;uint64_t final_digest=0;
    auto execute=[&](Id id,const FuturePolicy& p,const std::optional<FuturePolicy>& candidate){
        iq.limits.epoch_tasks=p.epoch_tasks;RunAudit audit;
        auto receipt=active_session->execute(id,*graph.graph,hw,iq,p,candidate,[&](const PhysicalResult& x){return std::make_unique<AuditedBackend>(x,audit);});
        need(audit.done&&audit.gpu&&audit.cpu&&audit.h2d&&audit.d2h&&receipt.execution.terminal==Credits{}&&receipt.scoped.size()==receipt.execution.proofs,"actual mixed");
        need(receipt.execution.h2d==audit.h2d&&receipt.execution.d2h==audit.d2h,"actual DMA");
        for(const auto& o:receipt.scoped){
            raw<<"{\"type\":\"observation\",\"window_id\":"<<id<<",\"version\":"<<receipt.cost_version<<",\"epoch_tasks\":"<<receipt.epoch_tasks
                <<",\"step\":"<<o.step<<",\"elapsed_ns\":"<<o.elapsed_ns<<",\"snapshot\":"<<o.query.snapshot
                <<",\"qualification\":"<<o.query.qualification<<",\"dataset\":"<<o.query.calibration_dataset
                <<",\"window_kind\":"<<int(o.query.window_kind)<<",\"key\":";
            key_json(raw,o.query.key);raw<<"}\n";
        }
        ++runs;proofs+=receipt.execution.proofs;final_digest=audit.digest;
        std::cout<<"{\"id\":"<<id<<",\"pressure\":"<<receipt.pressure<<",\"version\":"<<receipt.cost_version<<",\"window\":"<<receipt.epoch_tasks
            <<",\"decision\":"<<int(receipt.decision)<<",\"wall_ns\":"<<receipt.execution.wall_ns<<",\"baseline_ns\":"<<receipt.baseline_ns<<",\"candidate_ns\":"<<receipt.candidate_ns
            <<",\"plan_attempts\":"<<receipt.plan_attempts<<",\"selection_ns\":"<<receipt.selection_ns<<",\"binding_ns\":"<<receipt.binding_ns<<",\"verification_ns\":"<<receipt.verification_ns<<",\"control_reserved_bytes\":"<<receipt.control_reserved_bytes
            <<",\"native_planning_ns\":"<<receipt.execution.planning_ns<<",\"native_setup_ns\":"<<receipt.execution.setup_ns<<",\"native_dispatch_ns\":"<<receipt.execution.dispatch_ns
            <<",\"gpu\":"<<audit.gpu<<",\"cpu\":"<<audit.cpu<<",\"h2d\":"<<audit.h2d<<",\"d2h\":"<<audit.d2h<<",\"proofs\":"<<receipt.execution.proofs
            <<",\"device_resident\":"<<receipt.execution.resident[Resource::device_bytes]<<",\"digest\":\""<<audit.digest<<"\",\"terminal_zero\":true}\n";
        return receipt;
    };
    read(argv[1]);auto a=execute(1,base,{});auto cal_digest=final_digest;auto b=execute(2,alt,{});need(final_digest==cal_digest,"calibration same output");
    // Freeze same-scope empirical proposals before reading holdout data.
    base.cost_version=2;alt.cost_version=2;
    auto pa=propose_experimental_costs(a,base,901),pb=propose_experimental_costs(b,alt,902);
    need(!pa.empty()&&!pb.empty()&&propose_experimental_costs(a,alt,903).empty(),"matched scope only");
    need(propose_experimental_costs(a,FuturePolicy{1111,1,12,queries,copies,commit_queries,{},experimental},904).empty(),"same version not refreshed");
    auto bad=a;bad.scoped.front().elapsed_ns++;need(propose_experimental_costs(bad,base,904).empty(),"mismatched elapsed rejected");
    bad=a;bad.scoped.back().step=bad.scoped.front().step;need(propose_experimental_costs(bad,base,904).empty(),"duplicate step rejected");
    auto emit=[&](const auto& props,const FutureReceipt& source){
        for(const auto& p:props){
            raw<<"{\"type\":\"proposal\",\"source_window\":"<<source.window<<",\"source_version\":"<<source.cost_version
                <<",\"target_version\":2,\"snapshot\":"<<p.snapshot<<",\"policy\":"<<p.policy<<",\"window_kind\":"<<int(p.window_kind)
                <<",\"upper_ns\":"<<p.upper_ns<<",\"key\":";
            key_json(raw,p.key);raw<<"}\n";
        }
    };
    emit(pa,a);emit(pb,b);raw.flush();need(bool(raw),"calibration provenance");
    auto replace=[](auto& prices,const auto& props){for(const auto& p:props)for(auto& old:prices)if(old.key==p.key)old=p;};
    auto updated_base=experimental,updated_alt=prices24;replace(updated_base,pa);replace(updated_alt,pb);
    base.fallback=updated_base;alt.fallback=updated_alt;
    std::cout<<"{\"calibration_proposals\":"<<pa.size()+pb.size()<<",\"cross_pressure_rejected\":true,\"measured_qualification\":false}\n";
    read(argv[2]);(void)execute(3,base,{});auto holdout_digest=final_digest;
    auto chosen=execute(4,base,alt);need(final_digest==holdout_digest,"evaluation same output");
    need(chosen.decision==FutureDecision::improved||chosen.decision==FutureDecision::hysteresis||chosen.decision==FutureDecision::unknown_candidate,"bounded disposition");
    auto expensive=updated_alt;for(auto& p:expensive)p.upper_ns=1000000000;
    auto no_change=alt;no_change.fallback=expensive;
    auto retained=execute(5,base,no_change);
    need(retained.decision==FutureDecision::hysteresis&&final_digest==holdout_digest,"actual insufficient improvement");
    auto unknown=alt;unknown.fallback={};
    retained=execute(6,base,unknown);
    need(retained.decision==FutureDecision::unknown_candidate&&final_digest==holdout_digest,"actual unknown candidate");
    retained=execute(7,base,alt);
    need(retained.decision==FutureDecision::budget&&session.remaining()==0&&final_digest==holdout_digest,"actual budget");
    // A separate controller, initially roomy, then a real admitted
    // storage/credit contraction at a successfully sealed frontier.
    FutureFeedbackSession pressure_session(1,15);active_session=&pressure_session;
    FuturePolicy roomy{1112,1,24,queries24,copies24,commits24,{},prices24};
    auto wide=execute(8,roomy,{});
    const uint64_t tight_cap=8ULL*1024*1024;
    need(wide.execution.resident[Resource::device_bytes]>tight_cap&&final_digest==holdout_digest&&
        !pressure_session.poisoned()&&pressure_session.last_completed_cost_version()==1,"roomy sealed before contraction");
    const auto original_cap=profile.admitted[Resource::device_bytes];
    // Admission limits, not artificial host/GPU memory consumption.
    profile.admitted[Resource::device_bytes]=tight_cap;
    storage[1].capacity_bytes=tight_cap;
    auto tq=queries,ta=queries24;
    auto tc=copies,td=copies24;
    auto tm=commit_queries,tn=commits24;
    // Explicit new test-only conservative registrations; no empirical
    // receipt is copied or relabeled across resource scopes.
    auto tprice=experimental,aprice=experimental;
    auto rekey=[](auto& q,auto& c,auto& m,auto& prices,Id pressure){
        for(auto& x:q)x.query.key.pressure=pressure;
        for(auto& x:c)x.query.key.pressure=pressure;
        for(auto& x:m)x.query.key.pressure=pressure;
        for(auto& x:prices){x.key.pressure=pressure;x.policy+=pressure;}
    };
    rekey(tq,tc,tm,tprice,2111);rekey(ta,td,tn,aprice,2112);
    FuturePolicy tight{2111,2,12,tq,tc,tm,{},tprice};
    FuturePolicy large_tight{2112,2,24,ta,td,tn,{},aprice};
    auto constrained=execute(9,tight,large_tight);
    need(final_digest==holdout_digest&&constrained.execution.resident[Resource::device_bytes]<=tight_cap&&
        constrained.cost_version==2&&!pressure_session.poisoned()&&pressure_session.last_completed_cost_version()==2&&
        pressure_session.remaining()==0,"constrained future seal");
    std::cout<<"{\"pressure_contraction\":true,\"original_admitted_bytes\":"<<original_cap
        <<",\"tight_admitted_bytes\":"<<tight_cap<<",\"roomy_resident_bytes\":"<<wide.execution.resident[Resource::device_bytes]
        <<",\"tight_resident_bytes\":"<<constrained.execution.resident[Resource::device_bytes]
        <<",\"old_pressure\":"<<wide.pressure<<",\"new_pressure\":"<<constrained.pressure
        <<",\"decision\":"<<int(constrained.decision)<<",\"version\":"<<constrained.cost_version
        <<",\"future_only\":true,\"exact\":true}\n";
    raw.flush();need(bool(raw),"complete raw evidence");
    need(swap_quiet(before,discover_host(2))&&rss()<=profile.admitted[Resource::host_bytes],"resource envelope");
    std::cout<<"{\"runs\":"<<runs<<",\"proofs\":"<<proofs<<",\"rss\":"<<rss()<<",\"calibration_digest\":\""<<cal_digest<<"\",\"evaluation_digest\":\""<<holdout_digest<<"\",\"exact\":true,\"terminal_zero\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

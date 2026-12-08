#include "hetero/future_feedback.hpp"
#include "hetero/cpu_provider.hpp"
#include <array>
#include <fstream>
#include <cstring>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {
using Vec=std::array<uint64_t,4>;
constexpr DataVersion input{1,1,1};
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
struct Audit {size_t finishes{},aborts{},verified{};};
struct Backend final:DevicePlanBackend{
    Vec data;
    Audit& audit;
    bool fail,certify,retired{};
    std::unique_ptr<CpuProvider> cpu;
    std::array<uint64_t,4> outputs{};
    Backend(const Vec& v,Audit& a,bool f,bool safe=true):data(v),audit(a),fail(f),certify(safe){}
    Credits prepare(const PlanRequest& req,const ExecutionPlan& plan)override{
        need(req.data.size()==1&&req.data[0].version==input&&req.data[0].bytes==sizeof(Vec)&&plan.resident[Resource::host_bytes]==sizeof(Vec),"actual allocation");
        cpu=std::make_unique<CpuProvider>(req.profile,CpuLimits{1,sizeof(Id),1},std::vector<CpuImplementation>{{1,[this](int,std::span<const DataAccess> a,std::span<const std::byte> p){
            Id id;std::memcpy(&id,p.data(),sizeof id);
            need(id&&id<=3&&a.size()==1&&a[0].data==input&&!a[0].write,"actual read");
            uint64_t x=0;for(auto v:data)x+=v+id;outputs[id]=x;
            if(fail)throw std::runtime_error("injected CPU body");
        }}});
        return plan.resident;
    }
    std::vector<ReplicaSlot> replica_slots()const override{return {{{input,1},1,sizeof(Vec)}};}
    bool available(const PlanStep&)const override{return cpu->available();}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> a)override{
        need(!retired&&s.kind==StepKind::compute&&s.device==1,"actual route");
        return cpu->submit({s.implementation,op,a,std::as_bytes(std::span(&s.task,1))});
    }
    void finalize(const PlanStep& s)override{
        uint64_t sum=data[0]+data[1]+data[2]+data[3]+4*s.task;
        need(outputs.at(s.task)==sum,"independent oracle");++audit.verified;
    }
    std::optional<uint64_t> cpu_epoch()const override{return cpu->completion_epoch();}
    void wait_cpu(uint64_t e)override{cpu->wait_completion(e);}
    void retire(ReplicaKey k)override{need(k==ReplicaKey{input,1}&&!retired,"actual retire");retired=true;}
    void finish()override{need(retired&&cpu->stats().completed==3,"actual finish");cpu.reset();++audit.finishes;}
    bool abort()noexcept override{cpu.reset();++audit.aborts;return certify;}
};
}
int main(int argc,char** argv){try{
    need(argc==3,"future_feedback_real 420.yuv 550.yuv");
    auto host=discover_host(1);HostPolicy hp{};hp.reserve_bytes=8ULL*1024*1024*1024;
    hp.ceilings[Resource::host_bytes]=32*1024*1024;
    hp.ceilings[Resource::cpu_lanes]=1;hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=4;
    auto p=admit_host(host,hp);need(p.cpu_ids.size()==1,"actual core admission");
    std::array<HardwareDevice,1> devices{{{1,1,DeviceKind::cpu,true,1,{}}}};
    std::array<HardwareStorage,1> storage{{{1,Location::host,65536,64}}};
    HardwareProfileView hw{1,host,p,devices,storage,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Capability cap{10,1,10,1,DeviceKind::cpu,4,4,false,false,false,c};
    std::array<Capability,1> caps{cap};std::array<RegisteredVariant,1> variants{{{cap,{},ReaderProofMode::terminal}}};
    DeclaredVersion v{input,32,VersionOrigin::external,false,true};
    DataAccess access{input,0,32,false};std::array<TaskDeclaration,3> ts;
    for(size_t i=0;i<ts.size();++i)ts[i]={{i+1,10,0,0,{},std::span(&access,1),4},10,caps};
    auto graph=generate_semantic_graph({std::span(&v,1),ts,{}});need(bool(graph.graph),"semantic declaration");
    std::array<InitialReplica,1> loc{{{input,1}}};
    CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=k.toolchain=k.driver=k.provider=1;
    k.operation=10;k.implementation=1;k.equivalence=10;k.device=1;
    k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;k.work_units=4;k.batch=k.workers=1;k.slots=k.link=k.bytes=0;
    auto k2=k;k2.pressure=2;
    CostQuery q{k,1,1,1,CostWindowKind::route_service},q2{k2,1,1,1,CostWindowKind::route_service};
    std::array<RouteCostQuery,3> qs{{{1,q},{2,q},{3,q}}},qs2{{{1,q2},{2,q2},{3,q2}}};
    std::array<ConservativeCost,1> base_cost{{{k,1,1,CostWindowKind::route_service,100000}}},next_cost{{{k2,1,2,CostWindowKind::route_service,95000}}};
    FutureInput inq{};inq.variants=variants;inq.replicas=loc;inq.control_bytes=8*1024*1024;
    FuturePolicy base{1,1,0,qs,{},{},{},base_cost},next{2,2,1,qs2,{},{},{},next_cost};
    size_t successful=0,proofs=0,failures=0,denied=0,uncertified=0,poison_rejects=0,factory_rejects=0;
    for(int region=1;region<=2;++region){
        std::ifstream stream(argv[region],std::ios::binary);Vec data{};stream.read(reinterpret_cast<char*>(data.data()),sizeof(data));need(bool(stream),"actual video record");
        Audit audit;FutureFeedbackSession session(3,15);
        auto factory=[&](const PhysicalResult&){return std::make_unique<Backend>(data,audit,false);};
        auto run=[&](Id w,const FuturePolicy& b,const std::optional<FuturePolicy>& n,FutureDecision expected){
            auto r=session.execute(w,*graph.graph,hw,inq,b,n,factory);
            need(r.decision==expected&&r.observations.size()==3&&r.execution.proofs==3&&r.execution.terminal==Credits{}&&!r.execution.route_changes,"actual future receipt");
            need(r.plan_attempts==(n&&expected!=FutureDecision::budget?2:1)&&
                r.control_reserved_bytes==inq.control_bytes,"bounded control accounting");
            ++successful;proofs+=r.execution.proofs;return r;
        };
        next_cost[0].upper_ns=95000;
        run(1,base,next,FutureDecision::hysteresis);
        next_cost[0].upper_ns=50000;
        auto selected=run(2,base,next,FutureDecision::improved);
        need(selected.cost_version==2&&selected.epoch_tasks==1&&session.last_completed_cost_version()==2,"future changed scope");
        base.cost_version=2;next.cost_version=3;next.fallback={};
        run(3,base,next,FutureDecision::unknown_candidate);
        next.fallback=next_cost;
        run(4,base,next,FutureDecision::budget);
        auto reject=[&](Id w,const FuturePolicy& b){
            bool failed=false;try{session.execute(w,*graph.graph,hw,inq,b,{},factory);}catch(const std::logic_error&){failed=true;}
            need(failed,"reject stale window or cost");++denied;
        };
        reject(4,base);
        // A stale hardware snapshot cannot be used as the required baseline.
        // It consumes a fresh window only after structural scope admission.
        auto stale_q=qs;for(auto& q:stale_q)q.query.snapshot=99;
        auto stale_scope=base;stale_scope.queries=stale_q;
        size_t factory_calls=0;bool stale_failed=false;
        try{session.execute(5,*graph.graph,hw,inq,stale_scope,{},[&](const PhysicalResult& x){++factory_calls;return factory(x);});}
        catch(const std::logic_error& e){stale_failed=std::string(e.what())=="no legal future baseline";}
        need(stale_failed&&!factory_calls&&session.last_completed_cost_version()==2,"stale scope pre-backend");++denied;
        auto stale=base;stale.cost_version=1;reject(6,stale);
        bool fault=false;try{
            auto fault_factory=[&](const PhysicalResult&){return std::make_unique<Backend>(data,audit,true);};
            auto newer=base;newer.cost_version=4;
            session.execute(6,*graph.graph,hw,inq,newer,{},fault_factory);
        }catch(const std::exception& e){fault=std::string(e.what())=="provider failed";}
        need(fault&&audit.aborts==1&&session.last_completed_cost_version()==2,"actual fault rollback");++failures;
        need(session.poisoned(),"certified failure conservatively poisons");
        auto blocked=[&](FutureFeedbackSession& target,Id w){
            size_t calls=0;bool refused=false;
            const auto version=target.last_completed_cost_version();const auto budget=target.remaining();
            try{target.execute(w,*graph.graph,hw,inq,base,next,[&](const PhysicalResult& x){++calls;return factory(x);});}
            catch(const std::logic_error& e){refused=std::string(e.what())=="future session poisoned";}
            need(refused&&!calls&&target.poisoned()&&target.last_completed_cost_version()==version&&target.remaining()==budget,"poison before lowering/factory");++poison_rejects;
        };
        blocked(session,6);blocked(session,7);
        // Fixture joined its CPU worker in abort; fresh explicitly
        // authorized owner, not a reset or retry of the poisoned session.
        FutureFeedbackSession fresh(0,15);
        auto recovered=fresh.execute(7,*graph.graph,hw,inq,base,{},factory);
        need(recovered.execution.proofs==3&&recovered.execution.terminal==Credits{}&&!fresh.poisoned(),"fresh externally safe owner");
        ++successful;proofs+=recovered.execution.proofs;
        need(audit.finishes==5&&audit.verified==15,"complete actual CPU oracle");
        // Separate owner for the refusal-to-certify regression. Actual
        // CPU body runs and worker joins, but backend refuses certification.
        Audit unsafe;FutureFeedbackSession refused(1,15);
        auto initial=refused.execute(1,*graph.graph,hw,inq,base,{},[&](const PhysicalResult&){return std::make_unique<Backend>(data,unsafe,false);});
        need(initial.execution.proofs==3&&!refused.poisoned(),"pre-fault completed owner");
        ++successful;proofs+=initial.execution.proofs;
        auto newer=base;newer.cost_version=4;bool unsealed=false;
        try{refused.execute(2,*graph.graph,hw,inq,newer,{},[&](const PhysicalResult&){return std::make_unique<Backend>(data,unsafe,true,false);});}
        catch(const std::exception& e){unsealed=std::string(e.what())=="device backend abort not certified";}
        need(unsealed&&unsafe.aborts==1&&unsafe.finishes==1&&refused.poisoned()&&refused.last_completed_cost_version()==2,"uncertified abort latched");++uncertified;
        blocked(refused,3);blocked(refused,4);
        need(unsafe.finishes==1&&unsafe.verified==3,"no execution after refusal");
        FutureFeedbackSession broken_factory(0,15);bool factory_failed=false;
        try{broken_factory.execute(1,*graph.graph,hw,inq,base,{},[](const PhysicalResult&)->std::unique_ptr<DevicePlanBackend>{throw std::runtime_error("factory failure");});}
        catch(const std::runtime_error& e){factory_failed=std::string(e.what())=="factory failure";}
        need(factory_failed&&broken_factory.poisoned()&&!broken_factory.last_completed_cost_version(),"unknown factory state");++factory_rejects;
        blocked(broken_factory,2);
        base.cost_version=1;next.cost_version=2;
    }
    need(swap_quiet(host,discover_host(2)),"swap quiet");
    std::cout<<"{\"successful\":"<<successful<<",\"proofs\":"<<proofs<<",\"faults\":"<<failures<<",\"rejected\":"<<denied<<",\"uncertified\":"<<uncertified<<",\"poison_rejects\":"<<poison_rejects<<",\"factory_rejects\":"<<factory_rejects<<",\"exact\":true,\"terminal_zero\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

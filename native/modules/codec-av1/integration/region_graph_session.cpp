// D01 bounded owning plan reuse for the existing B05 host-mediated RD graph.
// Original B05 callback/owner semantics, fresh execution and proof on every call.
#include "region_plan_cache.hpp"
#include "hetero/generated_execution.hpp"
#include "hetero/optimization.hpp"
#include "hetero/host_profile.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <iostream>
#include <map>
#include <stdexcept>
#include <tuple>
#include <vector>
using namespace hetero;
namespace {
using Byte=uint8_t;
using Callback=int(*)(unsigned,const Byte*,size_t,Byte*,size_t);
using Clock=std::chrono::steady_clock;
uint64_t elapsed(Clock::time_point t){return uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count());}
struct Timing {
    uint64_t calls{},total{},admission{},build{},execute{};
    std::array<uint64_t,3> callback{};
};
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
struct Immediate final:CompletionEvent{
    explicit Immediate(const Operation& op):CompletionEvent(op){}
    EventStatus poll()override{return EventStatus::complete;}
    bool quiesce()noexcept override{return true;}
};
// Same normative callback contract as B05, never reused between executions.
struct Owner final:DevicePlanBackend{
    std::span<const Byte> input;
    Callback callback;
    Timing& timing;
    std::map<DataVersion,std::vector<Byte>> backing;
    std::map<DataVersion,bool> written;
    unsigned stage{},retired{};bool stopped{},committed{};
    Owner(std::span<const Byte> i,Callback c,Timing& t):input(i),callback(c),timing(t){}
    int invoke(unsigned stage,const Byte* in,size_t n,Byte* out,size_t m){
        auto start=Clock::now();auto rc=callback(stage,in,n,out,m);
        timing.callback.at(stage-1)+=elapsed(start);return rc;
    }
    Credits prepare(const PlanRequest& r,const ExecutionPlan& p)override{
        need(backing.empty()&&r.data.size()==3&&!stopped,"prepare extent");
        Credits c{};
        for(const auto& d:r.data){
            need(d.bytes&&d.bytes<=262144,"buffer cap");
            auto [it,ok]=backing.emplace(d.version,std::vector<Byte>(d.bytes));need(ok,"unique version");
            bool ext=d.initial_locations.size()==1&&d.initial_locations[0]==1;
            need(ext==(d.version.object==1),"external binding");
            written.emplace(d.version,ext);
            if(ext){need(input.size()==d.bytes,"actual input extent");std::copy(input.begin(),input.end(),it->second.begin());}
            c[Resource::host_bytes]+=d.bytes;
        }
        need(c==p.resident,"actual resident charge");return c;
    }
    bool available(const PlanStep&)const override{return !stopped;}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> a)override{
        need(!stopped&&s.device==1&&a.size()==2&&!a[0].write&&a[1].write&&!a[0].offset&&!a[1].offset,"exact descriptor");
        auto& in=backing.at(a[0].data);auto& out=backing.at(a[1].data);
        need(in.size()==a[0].bytes&&out.size()==a[1].bytes&&written.at(a[0].data),"published input");
        if(s.kind==StepKind::compute){
            need(s.task==stage+1&&s.implementation==8501+stage&&!written.at(a[1].data),"actual stage order");
            need(invoke(stage+1,in.data(),in.size(),out.data(),out.size())==0,"actual callback rejected");
            written.at(a[1].data)=true;++stage;
        }else{
            need(s.kind==StepKind::commit&&s.task==2&&stage==2&&written.at(a[1].data)&&!committed,"ordered trial commit");
            need(invoke(3,out.data(),out.size(),nullptr,0)==0,"trial commit failed");committed=true;
        }
        return std::make_unique<Immediate>(op);
    }
    void retire(ReplicaKey k)override{need(k.second==1&&backing.erase(k.first)==1,"retire actual version");++retired;}
    void finish()override{need(committed&&stage==2&&backing.empty()&&retired==3,"complete graph");stopped=true;}
    bool abort()noexcept override{backing.clear();stopped=true;return true;}
};
OptimizationResult build_plan(size_t bytes,const HostSnapshot& host,const ResourceProfile& p){
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,1,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,64ULL*1024*1024,1}}};
    HardwareProfileView hw{851,host,p,hd,hs,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    std::array<Capability,1> a{{{8501,8501,8501,1,DeviceKind::cpu,1,65536,false,false,false,c}}};
    std::array<Capability,1> b{{{8502,8502,8502,1,DeviceKind::cpu,1,65536,false,false,false,c}}};
    Capability commit{8503,8503,8503,1,DeviceKind::cpu,1,65536,false,false,false,c};
    std::array<RegisteredVariant,3> reg{{{a[0],{},ReaderProofMode::terminal},{b[0],{},ReaderProofMode::terminal},{commit,{},ReaderProofMode::terminal}}};
    std::array<RegisteredCommit,1> commits{{{1,commit}}};
    DataVersion src{1,1,1},finalists{1,2,1},decision{1,3,1};
    std::array<DeclaredVersion,3> vs{{{src,bytes,VersionOrigin::external,false,true},{finalists,262144,VersionOrigin::produced,false,true},{decision,8,VersionOrigin::produced,false,true}}};
    std::array<DataAccess,2> x{{{src,0,bytes,false},{finalists,0,262144,true}}},y{{{finalists,0,262144,false},{decision,0,8,true}}};
    std::array<Dependency,1> dep{{{1,DependencyKind::published}}};
    std::array<TaskDeclaration,2> ts{{{{1,8501,0,0,{},x,1},8501,a},{{2,8502,1,1,dep,y,1},8502,b}}};
    auto g=generate_semantic_graph({vs,ts,{}});need(bool(g.graph),"generated region graph");
    std::array<InitialReplica,1> init{{{src,1}}};
    std::vector<ConservativeCost> prices;
    auto query=[&](Capability cap){
        CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=851;k.toolchain=k.driver=k.provider=851;
        k.operation=cap.operation;k.implementation=cap.implementation;k.equivalence=cap.equivalence;k.device=1;
        k.shape=bytes;k.precision=8;k.layout=k.residency=k.pressure=k.protocol=851;k.work_units=k.batch=k.workers=1;k.slots=k.link=k.bytes=0;
        prices.push_back({k,851,Id(85100+prices.size()),CostWindowKind::route_service,1000000000});
        return CostQuery{k,851,851,851,CostWindowKind::route_service};
    };
    std::array<RouteCostQuery,2> rq{{{1,query(a[0])},{2,query(b[0])}}};
    std::array<CommitCostQuery,1> cq{{{2,query(commit)}}};
    OptimizationInput oi{};oi.variants=reg;oi.replicas=init;oi.queries=rq;oi.commits=commits;oi.commit_queries=cq;oi.fallback=prices;oi.control_bytes=16*1024*1024;
    auto plan=optimize_frontier(*g.graph,hw,oi);
    need(plan.registered.baseline.status==PhysicalStatus::valid&&plan.edge_plan&&plan.edge_plan->status==PhysicalStatus::valid&&plan.edges.certificates.size()==1&&verify_edge_rewrite(*g.graph,plan.edges,hw,reg),"actual certificate and both plans");
    need(plan.baseline_path.valid&&plan.edge_path.valid,"critical path proof");
    return plan;
}
using Key=std::tuple<size_t,int,uint32_t,uint32_t,bool,bool>;
struct Session {
    std::thread::id owner=std::this_thread::get_id();
    d01::RegionPlanCache<Key,OptimizationResult> cache;
    bool failed{};
    Timing timing;
};
}
extern "C" int r5_d01_region_open(void** out) noexcept {
    if(!out)return 1;
    *out=nullptr;
    try{*out=new Session();return 0;}catch(...){return 1;}
}
extern "C" int r5_d01_region_run(void* handle,const Byte* input,size_t bytes,Callback cb,unsigned rewritten,uint64_t* result,size_t result_count) noexcept {
    auto* session=static_cast<Session*>(handle);
    if(!session||session->owner!=std::this_thread::get_id()||session->failed)return 1;
    try {
        need(input&&bytes&&bytes<=65536&&cb&&result&&result_count==8&&rewritten<=1,"ABI bounds");
        std::fill_n(result,result_count,0);
        auto started=Clock::now();auto admitted_at=started;
        auto host=discover_host(851);HostPolicy hp{};hp.reserve_bytes=8ULL*1024*1024*1024;
        hp.ceilings[Resource::host_bytes]=64ULL*1024*1024;
        hp.ceilings[Resource::cpu_lanes]=hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=1;
        auto p=admit_host(host,hp);
        // Cached plans always use the complete fixed envelope; if pressure
        // reduces it, refuse this route rather than execute stale authority.
        need(p.cpu_ids.size()==1&&p.admitted==hp.ceilings&&!p.gpu_admitted,"fresh region admission");
        session->timing.admission+=elapsed(admitted_at);
        Key key{bytes,p.cpu_ids[0],p.logical_cpus,p.physical_cores,p.avx2,p.avx512f};
        auto receipt=session->cache.run(key,[&]{auto start=Clock::now();auto plan=build_plan(bytes,host,p);session->timing.build+=elapsed(start);return plan;},[&](const OptimizationResult& plan){
            const auto& selected=rewritten?*plan.edge_plan:plan.registered.baseline;
            auto start=Clock::now();
            Owner owner({input,bytes},cb,session->timing);
            auto s=execute_generated_plan(selected,owner,true,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier);
            need(s.computes==2&&s.commits==1&&s.proofs==3&&s.retired==3&&s.terminal==Credits{}&&owner.committed&&owner.stopped,"terminal proof");
            session->timing.execute+=elapsed(start);
            return std::array<uint64_t,8>{s.computes,s.commits,s.proofs,s.retired,plan.edges.certificates.size(),s.resident[Resource::host_bytes],uint64_t(plan.select_edges),uint64_t(rewritten)};
        });
        std::copy(receipt.begin(),receipt.end(),result);++session->timing.calls;session->timing.total+=elapsed(started);return 0;
    }catch(const std::exception& e){session->failed=true;std::cerr<<"D01_REGION_SESSION "<<e.what()<<'\n';return 1;}
    catch(...){session->failed=true;return 2;}
}
// Non-overlapping admission/build/execute intervals; callbacks are nested in execute.
// Owner thread only; failed sessions cannot produce a successful timing receipt.
extern "C" int r5_d01_region_profile(void* handle,uint64_t* result,size_t count) noexcept {
    auto* s=static_cast<Session*>(handle);
    if(!s||s->owner!=std::this_thread::get_id()||s->failed||!result||count!=8)return 1;
    const auto& t=s->timing;
    const std::array<uint64_t,8> values{t.calls,t.total,t.admission,t.build,t.execute,t.callback[0],t.callback[1],t.callback[2]};
    std::copy(values.begin(),values.end(),result);return 0;
}
extern "C" int r5_d01_region_close(void* handle,uint64_t* result,size_t result_count) noexcept {
    auto* session=static_cast<Session*>(handle);
    if(!session||session->owner!=std::this_thread::get_id())return 1;
    std::unique_ptr<Session> owner(session);
    if(session->failed||!result||result_count!=3)return 1;
    try{auto stats=session->cache.close();std::copy(stats.begin(),stats.end(),result);return 0;}
    catch(...){return 1;}
}

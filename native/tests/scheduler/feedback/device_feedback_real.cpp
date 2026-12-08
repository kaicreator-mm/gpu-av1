#include "hetero/device_feedback.hpp"
#include "hetero/host_profile.hpp"
#include <array>
#include <atomic>
#include <chrono>
#include <thread>
#include <cstring>
#include <iostream>
#include <sstream>
#include <fstream>
#include <stdexcept>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
constexpr size_t count=8;
constexpr uint64_t items=65536;
uint64_t calc(uint64_t seed,bool fast){
    uint64_t sum=0;uint32_t m=1,a=0;
    volatile unsigned rounds=64;
    if(fast)for(unsigned r=0;r<rounds;++r){m*=1664525U;a=a*1664525U+1013904223U;}
    for(uint64_t j=0;j<items;++j){
        uint32_t x=uint32_t(seed+j*2654435761ULL);
        if(fast)x=m*x+a;else for(unsigned r=0;r<rounds;++r)x=x*1664525U+1013904223U;
        sum+=x^(x>>13);
    }return sum;
}
uint64_t oracle(uint64_t seed){
    uint64_t sum=0;for(uint64_t j=0;j<items;++j){
        uint64_t x=(seed+j*2654435761ULL)&0xffffffffULL;
        for(unsigned r=0;r<64;++r)x=(x*1664525ULL+1013904223ULL)&0xffffffffULL;
        sum+=x^(x/8192);
    }return sum;
}
struct Fixture {
    ResourceProfile p;PlanDevice d{1,DeviceKind::cpu,1,1};PlanStorage s{1,Location::host,4096};
    Id loc=1;std::array<Variant,2> v{};
    std::vector<PlanData> data;std::array<std::array<DataAccess,2>,count> accesses{};std::vector<PlanTask> tasks;
    Fixture(ResourceProfile profile,Id session):p(std::move(profile)){
        d.lanes=uint32_t(p.cpu_ids.size());
        Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
        for(Id i=1;i<=2;++i)v[i-1]={{1,i,1,1,DeviceKind::cpu,items,items,false,false,false,c},{i==1?200000ULL:220000ULL,CostKind::conservative}};
        data.push_back({{session,100,1},8,std::span(&loc,1),true});
        for(Id id=1;id<=count;++id){
            data.push_back({{session,id,1},8,{},true});
            accesses[id-1]={DataAccess{{session,100,1},0,8,false},DataAccess{{session,id,1},0,8,true}};
            tasks.push_back({{id,1,0,0,{},accesses[id-1],items},1,v,{}});
        }
    }
    PlanRequest request(){return {p,1,std::span(&d,1),std::span(&s,1),data,{},tasks,{}};}
};
struct Backend final:DevicePlanBackend{
    std::unique_ptr<CpuProvider> cpu;
    std::array<uint64_t,count+1> backing{};
    std::array<uint64_t,count+1> expected{};
    std::array<bool,count+1> complete{};
    unsigned slow{},fast{},retired{},launches{};bool finish_ok{},aborted{},fault{},gate{},allow_rebind{};
    std::atomic<bool> release_first=false;
    bool switched_while_live{};
    explicit Backend(bool fail=false,bool gated=false,bool rebind=false):fault(fail),gate(gated),allow_rebind(rebind){backing[0]=7;for(Id i=1;i<=count;++i)expected[i]=oracle(7+i);}
    Credits prepare(const PlanRequest& r,const ExecutionPlan& p)override{
        need(p.resident[Resource::host_bytes]==sizeof(backing),"actual backing");
        std::vector<CpuImplementation> impl;
        for(Id i=1;i<=2;++i)impl.push_back({i,[&,i](int,std::span<const DataAccess>,std::span<const std::byte> payload){
            Id id;std::memcpy(&id,payload.data(),sizeof id);
            if(gate&&id==1){
                auto end=std::chrono::steady_clock::now()+std::chrono::seconds(3);
                while(!release_first&&std::chrono::steady_clock::now()<end)std::this_thread::yield();
                need(release_first,"live route not changed");
            }
            backing.at(id)=calc(backing[0]+id,i==2);
        }});
        cpu=std::make_unique<CpuProvider>(r.profile,CpuLimits{r.profile.cpu_ids.size(),sizeof(Id),2},std::move(impl));return p.resident;
    }
    bool can_rebind(const PlanStep& from,const PlanStep& to)const override{
        return allow_rebind&&from.task==to.task&&from.device==to.device&&to.implementation==2&&!complete[from.task];
    }
    bool available(const PlanStep&)const override{return cpu->available();}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> a)override{
        ++launches;if(s.implementation==1)++slow;else{
            ++fast;
            if(gate){need(s.task!=1&&!complete[1],"live task cannot be rebound");switched_while_live=true;release_first=true;}
        }
        return cpu->submit({s.implementation,op,a,std::as_bytes(std::span(&s.task,1))});
    }
    void finalize(const PlanStep& s)override{
        need(backing[s.task]==expected[s.task],"independent numeric reference");
        if(fault&&s.task==7)throw std::logic_error("actual partial frontier failure");
        complete[s.task]=true;
    }
    std::optional<uint64_t> cpu_epoch()const override{return cpu->completion_epoch();}
    void wait_cpu(uint64_t e)override{cpu->wait_completion(e);}
    void retire(ReplicaKey k)override{if(k.first.object!=100)need(complete.at(k.first.object),"retire proof");++retired;}
    void finish()override{need(retired==count+1&&cpu->stats().completed==count,"terminal actual operations");cpu.reset();finish_ok=true;}
    bool abort()noexcept override{release_first=true;cpu.reset();aborted=true;return true;}
};
}
int main(int argc,char** argv){try{
    need(argc<=2,"snapshot path");
    auto before=discover_host(1);HostPolicy hp{};hp.reserve_bytes=256*1024*1024;
    hp.ceilings[Resource::host_bytes]=64*1024*1024;
    hp.ceilings[Resource::cpu_lanes]=hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=1;
    auto p=admit_host(before,hp);
    need(p.cpu_ids.size()==1,"actual worker admission");
    Fixture first(p,1),second(p,2),third(p,3),fourth(p,4);
    DeviceFeedbackSession session(42,first.request(),16*1024*1024,DeviceExecution::epoch_barrier);
    Backend initial;
    auto a=session.execute(42,1,first.request(),initial);
    need(initial.finish_ok&&initial.slow==count&&!initial.fast&&a.cost_before==1&&a.cost_after==2&&a.updates==1&&a.observations.size()==count,"real first cost update");
    auto old=session.costs();
    Backend next;
    auto b=session.execute(42,2,second.request(),next);
    need(next.finish_ok&&next.fast==count&&!next.slow&&b.cost_before==a.cost_after&&b.measured_variants==count,"new future actual route");
    auto learned=session.costs();auto version=session.cost_version();
    Backend failed(true);bool denied=false;
    try{session.execute(42,3,third.request(),failed);}catch(const std::logic_error& e){denied=std::string(e.what())=="actual partial frontier failure";}
    need(denied&&failed.aborted&&failed.launches==7&&!failed.finish_ok&&session.cost_version()==version,"failed window cannot publish costs");
    auto after=session.costs();need(after.size()==learned.size(),"cost identity");
    for(auto [k,e]:learned)need(after.at(k).version==e.version&&after.at(k).cost.ns==e.cost.ns,"rollback costs");
    auto reject=[&](Id scope,Id win,PlanRequest req){Backend x;bool ok=false;try{session.execute(scope,win,req,x);}catch(const std::logic_error&){ok=true;}need(ok&&!x.launches&&!x.finish_ok,"invalid input before launch");};
    reject(42,3,third.request());reject(43,4,fourth.request());
    auto wrong=fourth.request();wrong.profile.snapshot+=1;reject(42,4,wrong);
    fourth.accesses[0][0].bytes=4;reject(42,4,fourth.request());fourth.accesses[0][0].bytes=8;
    Backend final;auto c=session.execute(42,4,fourth.request(),final);
    need(final.finish_ok&&final.fast==count&&c.cost_before==version,"valid subsequent frontier");
    // Fixture label stands for an externally authenticated evidence
    // identity; matching it alone is not cryptographic authentication.
    std::string evidence(64,'a');std::ostringstream snapshot;
    session.write_snapshot(snapshot,evidence);
    auto bytes=snapshot.str();
    auto invalid_restore=[&](const std::string& content,const std::string& digest,Id scope){
        DeviceFeedbackSession fresh(scope,first.request(),16*1024*1024,DeviceExecution::epoch_barrier);
        bool bad=false;try{std::istringstream in(content);fresh.restore_snapshot(in,digest);}catch(const std::logic_error&){bad=true;}
        need(bad&&fresh.cost_version()==1&&fresh.costs().empty(),"invalid snapshot must not change session");
    };
    invalid_restore(bytes,std::string(64,'b'),42);invalid_restore(bytes,evidence,43);
    invalid_restore(bytes+"extra",evidence,42);invalid_restore(bytes.substr(0,bytes.size()/2),evidence,42);
    DeviceFeedbackSession restored(42,first.request(),16*1024*1024,DeviceExecution::epoch_barrier);
    std::istringstream in(bytes);restored.restore_snapshot(in,evidence);
    need(restored.cost_version()==session.cost_version()&&restored.costs().size()==session.costs().size(),"restored identity");
    for(auto [k,e]:session.costs()){auto r=restored.costs().at(k);need(r.version==e.version&&r.cost.ns==e.cost.ns&&r.p50_ns==e.p50_ns,"restored cost values");}
    if(argc==2){std::ofstream file(argv[1]);restored.write_snapshot(file,evidence);file.close();need(bool(file),"persistent catalog file");}
    Fixture fifth(p,5);Backend resume;auto resumed=restored.execute(42,5,fifth.request(),resume);
    need(resume.finish_ok&&resume.fast==count&&resumed.cost_before==c.cost_after,"restored future actual route");
    // Explicit negative route certificates, no fabricated completion.
    Fixture badroute(p,6);
    Backend unsupported;
    auto rejected=execute_device_plan(badroute.request(),16*1024*1024,unsupported,false,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier,{},
        [](const PlanStep&,std::span<const Variant>){return DeviceRouteChoice{1,2,2};});
    need(unsupported.finish_ok&&unsupported.slow==count&&rejected.route_rejections>=count&&!rejected.route_changes,"provider denied route");
    Backend unknown(false,false,true);
    auto invalid=execute_device_plan(badroute.request(),16*1024*1024,unknown,false,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier,{},
        [](const PlanStep&,std::span<const Variant>){return DeviceRouteChoice{99,2,2};});
    need(unknown.finish_ok&&unknown.slow==count&&invalid.route_rejections>=count&&!invalid.route_changes,"unknown device denied");
    Backend over(false,false,true);badroute.v[1].capability.resources[Resource::host_bytes]=4096;
    auto charge=execute_device_plan(badroute.request(),16*1024*1024,over,false,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier,{},
        [](const PlanStep&,std::span<const Variant>){return DeviceRouteChoice{1,2,2};});
    need(over.finish_ok&&over.slow==count&&charge.route_rejections>=count&&!charge.route_changes,"different charge denied");
    // Real future route adjustment while a prior worker remains in flight.
    hp.allow_smt=true;hp.ceilings[Resource::cpu_lanes]=hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=2;
    auto dual=admit_host(before,hp);need(dual.cpu_ids.size()==2,"two actual logical workers required");
    Fixture live(dual,7);live.v[1].cost.ns=205000;
    DeviceFeedbackSession live_session(43,live.request(),16*1024*1024,DeviceExecution::epoch_barrier,false,true);
    Backend gated(false,true,true);auto l=live_session.execute(43,1,live.request(),gated);
    need(gated.finish_ok&&gated.switched_while_live&&gated.slow==7&&gated.fast==1&&l.execution.route_changes==1&&l.execution.live_at_route_change==1&&l.execution.proofs==count&&l.cost_after==2,"actual in-flight future route");
    unsigned switched=0;for(auto o:l.observations){
        if(o.implementation==2){need(o.task==8&&o.route_cost_version==2,"actual changed route version");++switched;}
        else need(!o.route_cost_version,"old admitted route unchanged");
    }
    need(switched==1,"exact changed route evidence");
    // Same transactional update must not escape a failed active graph.
    DeviceFeedbackSession rollback(44,live.request(),16*1024*1024,DeviceExecution::epoch_barrier,false,true);
    Backend failing(true,false,true);bool live_failed=false;
    try{rollback.execute(44,1,live.request(),failing);}catch(const std::logic_error& e){live_failed=std::string(e.what())=="actual partial frontier failure";}
    need(live_failed&&failing.aborted&&rollback.cost_version()==1&&rollback.costs().empty(),"tentative live cost rollback");
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"actual_windows\":4,\"failed_window\":true,\"actual_completed_steps\":"<<a.execution.completed_steps+b.execution.completed_steps+c.execution.completed_steps+resumed.execution.completed_steps
        <<",\"first_slow\":"<<initial.slow<<",\"second_fast\":"<<next.fast<<",\"fourth_fast\":"<<final.fast
        <<",\"cost_version_after_first\":"<<a.cost_after<<",\"cost_version_final\":"<<c.cost_after
        <<",\"feedback_ns\":"<<a.feedback_ns+b.feedback_ns+c.feedback_ns<<",\"first_wall_ns\":"<<a.execution.wall_ns<<",\"second_wall_ns\":"<<b.execution.wall_ns
        <<",\"live_policy_ns\":"<<l.execution.route_policy_ns<<",\"live_feedback_ns\":"<<l.feedback_ns<<",\"live_route_changes\":1,\"live_preserved\":1,\"live_physical_cores\":"<<dual.physical_cores<<",\"invalid_route_proposals_rejected\":3,\"live_failed_cost_rollback\":true,\"snapshot_restore\":true,\"invalid_snapshots_rejected\":4,\"restored_fast\":8,\"failed_cost_rollback\":true,\"invalid_requests_rejected\":4,\"exact\":true,\"terminal_zero\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

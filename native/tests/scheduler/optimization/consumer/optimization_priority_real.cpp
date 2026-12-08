#include "hetero/optimization.hpp"
#include "hetero/device_plan.hpp"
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
struct Audit {size_t finishes{},aborts{},verified{},describes{},prepares{};std::vector<Id> submits;};
struct Backend final:DevicePlanBackend{
    Vec data;
    Audit& audit;
    bool fail,certify,retired{};
    std::unique_ptr<CpuProvider> cpu;
    std::array<uint64_t,5> outputs{};
    Backend(const Vec& v,Audit& a,bool f,bool safe=true):data(v),audit(a),fail(f),certify(safe){}
    DeviceWork describe(const PlanStep& step)override{++audit.describes;return DevicePlanBackend::describe(step);}
    Credits prepare(const PlanRequest& req,const ExecutionPlan& plan)override{
        ++audit.prepares;
        need(req.data.size()==1&&req.data[0].version==input&&req.data[0].bytes==sizeof(Vec)&&plan.resident[Resource::host_bytes]==sizeof(Vec),"actual allocation");
        cpu=std::make_unique<CpuProvider>(req.profile,CpuLimits{1,sizeof(Id),1},std::vector<CpuImplementation>{{1,[this](int,std::span<const DataAccess> a,std::span<const std::byte> p){
            Id id;std::memcpy(&id,p.data(),sizeof id);
            need(id&&id<=4&&a.size()==1&&a[0].data==input&&!a[0].write,"actual read");
            uint64_t x=0;for(auto v:data)x+=v+id;outputs[id]=x;
            if(fail)throw std::runtime_error("injected CPU body");
        }}});
        return plan.resident;
    }
    std::vector<ReplicaSlot> replica_slots()const override{return {{{input,1},1,sizeof(Vec)}};}
    bool available(const PlanStep&)const override{return cpu->available();}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> a)override{
        need(!retired&&s.kind==StepKind::compute&&s.device==1,"actual route");
        audit.submits.push_back(s.task);
        return cpu->submit({s.implementation,op,a,std::as_bytes(std::span(&s.task,1))});
    }
    void finalize(const PlanStep& s)override{
        uint64_t sum=data[0]+data[1]+data[2]+data[3]+4*s.task;
        need(outputs.at(s.task)==sum,"independent oracle");++audit.verified;
    }
    std::optional<uint64_t> cpu_epoch()const override{return cpu->completion_epoch();}
    void wait_cpu(uint64_t e)override{cpu->wait_completion(e);}
    void retire(ReplicaKey k)override{need(k==ReplicaKey{input,1}&&!retired,"actual retire");retired=true;}
    void finish()override{need(retired&&cpu->stats().completed==4,"actual finish");cpu.reset();++audit.finishes;}
    bool abort()noexcept override{cpu.reset();++audit.aborts;return certify;}
};
}
int main(int argc,char** argv){try{
    need(argc==3,"optimization_priority_real 420.yuv 550.yuv");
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
    DataAccess access{input,0,32,false};std::array<TaskDeclaration,4> ts;
    for(size_t i=0;i<ts.size();++i)ts[i]={{i+1,10,0,0,{},std::span(&access,1),4},10,caps};

    std::array<InitialReplica,1> loc{{{input,1}}};
    CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=k.toolchain=k.driver=k.provider=1;
    k.operation=10;k.implementation=1;k.equivalence=10;k.device=1;
    k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;k.work_units=4;k.batch=k.workers=1;k.slots=k.link=k.bytes=0;
    CostQuery q{k,1,1,1,CostWindowKind::route_service};
    std::array<RouteCostQuery,4> qs{{{1,q},{2,q},{3,q},{4,q}}};
    std::array<ConservativeCost,1> policy{{{k,1,1,CostWindowKind::route_service,100000}}};
    constexpr uint64_t control=8*1024*1024+device_priority_control_bytes;
    std::array<Dependency,1> from2{{{2,DependencyKind::published}}},from3{{{3,DependencyKind::published}}};
    std::array<Dependency,2> join{{{1,DependencyKind::published},{3,DependencyKind::published}}};
    size_t runs=0,proofs=0,changes=0,rejected=0,faults=0;
    for(bool fanin:{false,true}){
        ts[2].semantic.dependencies=from2;
        ts[3].semantic.dependencies=fanin?std::span<const Dependency>(join):std::span<const Dependency>(from3);
        auto graph=generate_semantic_graph({std::span(&v,1),ts,{}});need(bool(graph.graph),"semantic declaration");
        OptimizationInput iq{};iq.variants=variants;iq.replicas=loc;iq.queries=qs;iq.fallback=policy;iq.control_bytes=control;
        auto optimized=optimize_frontier(*graph.graph,hw,iq);
        const auto& physical=optimized.registered.baseline;
        need(physical.status==PhysicalStatus::valid&&physical.request&&optimized.baseline_path.valid,"physical rank");
        std::vector<uint64_t> rank(physical.plan.steps.size());
        for(const auto& x:optimized.baseline_path.priorities)rank.at(x.step)=x.remaining_ns;
        need(physical.plan.steps.size()==4&&physical.plan.steps.front().task==1,"stable identity baseline");
        for(int region=1;region<=2;++region){
            std::ifstream stream(argv[region],std::ios::binary);Vec data{};stream.read(reinterpret_cast<char*>(data.data()),sizeof(data));need(bool(stream),"actual video");
            std::vector<Id> baseline;
            for(size_t prefix:{size_t(0),size_t(1),size_t(4)}){
                Audit audit;Backend backend(data,audit,false);
                auto req=physical.request->execution_view();
                auto result=prefix?execute_device_plan_prioritized(req,control,physical.plan,backend,{rank,prefix},true):
                    execute_device_plan_checked(req,control,physical.plan,backend,false,DeviceDispatch::queues,true,DeviceExecution::rolling);
                need(result.proofs==4&&result.completed_steps==4&&result.retired==1&&result.terminal==Credits{}&&
                    !result.route_changes&&audit.finishes==1&&audit.verified==4&&audit.submits.size()==4,"actual complete");
                if(!prefix){baseline=audit.submits;need(baseline.front()==1&&!result.priority_reorders,"baseline actual");}
                else if(prefix==1)need(audit.submits==baseline&&!result.priority_reorders,"bounded identity");
                else{need(audit.submits.front()==2&&audit.submits!=baseline&&result.priority_reorders>0,"actual priority admission changed");++changes;}
                std::cout<<"{\"family\":"<<(fanin?1:0)<<",\"region\":"<<region<<",\"prefix\":"<<prefix<<",\"order\":[";
                for(size_t i=0;i<audit.submits.size();++i)std::cout<<(i?",":"")<<audit.submits[i];
                std::cout<<"],\"proofs\":"<<result.proofs<<",\"priority_reorders\":"<<result.priority_reorders<<",\"priority_ns\":"<<result.priority_ns<<",\"wall_ns\":"<<result.wall_ns<<"}\n";
                ++runs;proofs+=result.proofs;
            }
            auto deny=[&](const ExecutionPlan& plan,std::span<const uint64_t> ranks,size_t prefix,uint64_t bytes){
                Audit audit;Backend backend(data,audit,false);bool failed=false;
                try{(void)execute_device_plan_prioritized(physical.request->execution_view(),bytes,plan,backend,{ranks,prefix});}
                catch(const std::logic_error&){failed=true;}
                need(failed&&!audit.describes&&!audit.prepares&&audit.submits.empty()&&!audit.aborts,"reject before backend");++rejected;
            };
            auto bad=rank;bad[0]++;
            deny(physical.plan,bad,4,control);
            deny(physical.plan,std::span<const uint64_t>(rank).first(3),4,control);
            deny(physical.plan,rank,0,control);
            deny(physical.plan,rank,1025,control);
            auto altered=physical.plan;altered.steps[0].end_ns++;
            deny(altered,rank,4,control);
            // Same graph lowered under an explicitly smaller control reserve.
            auto small=lower_baseline_with_commits(*graph.graph,hw,variants,loc,qs,{},{},{},{},policy,{},1024);
            need(small.status==PhysicalStatus::valid&&small.request,"small control plan");
            Audit audit;Backend backend(data,audit,false);bool refused=false;
            try{(void)execute_device_plan_prioritized(small.request->execution_view(),1024,small.plan,backend,{rank,4});}
            catch(const std::logic_error&){refused=true;}
            need(refused&&!audit.describes&&!audit.prepares&&audit.submits.empty(),"priority control refusal");++rejected;
            Audit fault;Backend broken(data,fault,true);bool failed=false;
            try{(void)execute_device_plan_prioritized(physical.request->execution_view(),control,physical.plan,broken,{rank,4});}
            catch(const std::exception& e){failed=std::string(e.what())=="provider failed";}
            need(failed&&fault.aborts==1&&!fault.finishes&&fault.submits.size()==1&&fault.submits[0]==2,"actual priority fault quarantine");++faults;
        }
    }
    need(runs==12&&proofs==48&&changes==4&&rejected==24&&faults==4,"actual totals");
    need(swap_quiet(host,discover_host(2)),"swap quiet");
    std::cout<<"{\"runs\":"<<runs<<",\"proofs\":"<<proofs<<",\"changed_orders\":"<<changes<<",\"pre_backend_rejects\":"<<rejected<<",\"faults\":"<<faults<<",\"exact\":true,\"terminal_zero\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

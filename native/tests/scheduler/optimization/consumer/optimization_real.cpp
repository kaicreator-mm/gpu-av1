#include "hetero/optimization.hpp"
#include "hetero/device_plan.hpp"
#include "hetero/cpu_provider.hpp"
#include <fstream>
#include <cstring>
#include <algorithm>
#include <utility>
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void need(bool x,const char* msg){++checks;if(!x)throw std::runtime_error(msg);}}
namespace {
using Vec=std::array<uint64_t,4>;
struct Backend final:DevicePlanBackend{
    const Vec& input;
    bool fanin;
    const ExecutionPlan& expected;
    std::map<DataVersion,Vec> backing;
    std::unique_ptr<CpuProvider> cpu;
    size_t retired{},completed{};
    Backend(const Vec& x,bool f,const ExecutionPlan& plan):input(x),fanin(f),expected(plan){}
    Credits prepare(const PlanRequest& req,const ExecutionPlan& plan)override{
        need(plan.resident==expected.resident&&plan.retirements==expected.retirements&&plan.epochs==expected.epochs&&plan.steps.size()==expected.steps.size()&&plan.estimated_ns==expected.estimated_ns,"plan identity");
        for(size_t i=0;i<plan.steps.size();++i){
            const auto& a=plan.steps[i];const auto& b=expected.steps[i];
            need(a.kind==b.kind&&a.task==b.task&&a.device==b.device&&a.implementation==b.implementation&&a.charge==b.charge&&a.predecessors==b.predecessors&&a.start_ns==b.start_ns&&a.end_ns==b.end_ns,"step identity");
        }
        Credits allocated{};
        for(const auto& d:req.data){
            need(d.bytes==sizeof(Vec)&&d.sealed_ephemeral,"exact whole backing");
            auto [it,ok]=backing.emplace(d.version,Vec{});need(ok,"unique backing");
            if(!d.initial_locations.empty()){need(d.initial_locations.size()==1&&d.initial_locations[0]==1&&d.version.object==1,"actual source");it->second=input;}
            allocated[Resource::host_bytes]+=d.bytes;
        }
        need(allocated==plan.resident,"actual resident allocation");
        auto execute=[this](std::span<const DataAccess> a){
            if(a.size()!=2&&a.size()!=3)throw std::runtime_error("actual descriptor");
            const auto& x=std::as_const(backing).at(a[0].data);
            if(a[0].write||!a.back().write||a.back().offset||a.back().bytes!=sizeof(Vec))throw std::runtime_error("actual write");
            auto& dst=backing.at(a.back().data);
            if(a.size()==3){
                if(a[1].write||!fanin)throw std::runtime_error("join descriptor");
                const auto& y=std::as_const(backing).at(a[1].data);
                for(size_t j=0;j<4;++j)dst[j]=x[j]+y[j];
            }else for(size_t j=0;j<4;++j)dst[j]=x[j]+1;
        };
        std::vector<CpuImplementation> bodies{{1,[execute](int,std::span<const DataAccess> a,std::span<const std::byte>){execute(a);}}};
        cpu=std::make_unique<CpuProvider>(req.profile,CpuLimits{2,64,4},std::move(bodies));
        return allocated;
    }
    bool available(const PlanStep&)const override{return cpu->available();}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> a)override{
        need(s.kind==StepKind::compute&&s.device==1,"actual CPU route");
        return cpu->submit({s.implementation,op,a,{}});
    }
    std::optional<uint64_t> cpu_epoch()const override{return cpu->completion_epoch();}
    void wait_cpu(uint64_t e)override{cpu->wait_completion(e);}
    void retire(ReplicaKey k)override{
        need(k.second==1,"storage identity");
        const auto& v=backing.at(k.first);
        for(size_t j=0;j<4;++j){
            auto x=input[j];uint64_t want{};
            switch(k.first.object){
                case 1:want=x;break;
                case 2:want=x+1;break;
                case 3:want=x+(fanin?1:2);break;
                case 4:want=fanin?2*x+2:x+3;break;
                default:throw std::runtime_error("unexpected version");
            }
            need(v[j]==want,"independent byte oracle");
        }
        ++retired;
    }
    void finish()override{completed=cpu->stats().completed;need(completed==expected.steps.size()&&retired==backing.size()&&!cpu->stats().failed,"actual completion");cpu.reset();}
    bool abort()noexcept override{cpu.reset();return true;}
};
}
int main(int argc,char** argv){try{
    need(argc==3,"optimization_real calibration.yuv holdout.yuv");
    auto host=discover_host(1);HostPolicy hp{};hp.reserve_bytes=8ULL*1024*1024*1024;
    hp.ceilings[Resource::host_bytes]=32*1024*1024;hp.ceilings[Resource::cpu_lanes]=2;
    hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=8;
    auto p=admit_host(host,hp);need(p.cpu_ids.size()==2,"actual worker admission");
    constexpr uint64_t control=8*1024*1024;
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
    
    CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=1;k.toolchain=k.driver=k.provider=1;
    k.operation=10;k.implementation=1;k.equivalence=10;k.device=1;k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;
    k.work_units=4;k.batch=k.workers=1;k.slots=k.link=k.bytes=0;
    CostQuery q{k,1,1,1,CostWindowKind::route_service};
    std::array<RouteCostQuery,3> queries{{{1,q},{2,q},{3,q}}};
    std::array<ConservativeCost,1> policy{{{k,1,1,CostWindowKind::route_service,100}}};
    std::array<InitialReplica,1> loc{{{in,1}}};
    size_t runs=0,proofs=0,retired=0,comparisons=0,removed=0;
    for(bool fanin:{false,true}){
        b[0].data=fanin?in:mid;
        std::array<TaskDeclaration,3> ts{{
            {{1,10,0,0,{},a,4},10,caps},
            {{2,10,0,0,dep1,b,4},10,caps},
            {{3,10,0,0,dep2,fanin?std::span<const DataAccess>(join):std::span<const DataAccess>(d),4},10,caps}}};
        auto gen=generate_semantic_graph({vs,ts,{}});need(bool(gen.graph),"canonical family");
        OptimizationInput iq{};iq.variants=variants;iq.replicas=loc;iq.queries=queries;iq.fallback=policy;iq.control_bytes=control;
        auto optimized=optimize_frontier(*gen.graph,hw,iq);
        need(optimized.edges.certificates.size()==2&&verify_edge_rewrite(*gen.graph,optimized.edges,hw,variants),"actual certificate");
        need(optimized.registered.selected==0&&!optimized.select_edges&&optimized.edge_plan,"baseline on tie");
        need(optimized.edge_plan->status==PhysicalStatus::valid&&optimized.registered.baseline.status==PhysicalStatus::valid,"both executable");
        for(int region=1;region<=2;++region){
            std::ifstream stream(argv[region],std::ios::binary);
            for(size_t sample=0;sample<4;++sample){
                Vec input{};stream.read(reinterpret_cast<char*>(input.data()),sizeof(input));need(bool(stream),"actual source");
                for(bool rewritten:{false,true}){
                    const auto& physical=rewritten?*optimized.edge_plan:optimized.registered.baseline;
                    Backend backend(input,fanin,physical.plan);
                    auto result=execute_device_plan(physical.request->execution_view(),physical.request->control_bytes(),backend);
                    need(result.proofs==3&&result.proofs==backend.completed&&result.retired==4&&result.terminal==Credits{},"real proof ledger");
                    ++runs;proofs+=result.proofs;retired+=result.retired;
                    if(rewritten){++comparisons;removed+=optimized.edges.certificates.size();}
                }
            }
        }
    }
    need(runs==32&&proofs==96&&comparisons==16&&retired==128&&removed==32,"actual counts");
    need(swap_quiet(host,discover_host(2)),"swap quiet");
    std::cout<<"{\"runs\":"<<runs<<",\"comparisons\":"<<comparisons<<",\"proofs\":"<<proofs<<",\"retired\":"<<retired<<",\"certified_removed\":"<<removed<<",\"exact\":true,\"terminal_zero\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

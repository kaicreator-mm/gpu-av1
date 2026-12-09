#include "hetero/strategy_search.hpp"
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
    const GroupPhysicalResult* group;
    const ExecutionPlan& expected;
    std::map<DataVersion,Vec> backing;
    std::unique_ptr<CpuProvider> cpu;
    size_t retired{},completed{};
    Backend(const Vec& x,const GroupPhysicalResult* g,const ExecutionPlan& plan):input(x),group(g),expected(plan){}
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
        auto execute=[this](Id impl,std::span<const DataAccess> a){
            auto read=std::find_if(a.begin(),a.end(),[](auto x){return !x.write;});
            if(read==a.end()||read->offset||read->bytes!=sizeof(Vec))throw std::runtime_error("read descriptor");
            const auto& src=std::as_const(backing).at(read->data);
            if(impl==1){
                if((a.size()!=2&&a.size()!=3)||!a.back().write||a.back().offset||a.back().bytes!=sizeof(Vec))throw std::runtime_error("baseline write");
                auto& dst=backing.at(a.back().data);
                if(a.size()==3){
                    if(a[1].write||a[1].offset||a[1].bytes!=sizeof(Vec))throw std::runtime_error("join read");
                    const auto& other=std::as_const(backing).at(a[1].data);
                    for(size_t j=0;j<4;++j)dst[j]=src[j]+other[j];
                }else for(size_t j=0;j<4;++j)dst[j]=src[j]+1;
                return;
            }
            if(!group||group->implementation!=impl)throw std::runtime_error("group binding");
            // Actual registered test body consumes the owned output
            // mapping, including split coverage; all outputs publish
            // only after the single real terminal provider event.
            for(const auto& o:group->outputs){
                auto write=std::find_if(a.begin(),a.end(),[&](auto x){return x.write&&x.data==o.version;});
                if(write==a.end()||o.offset%8||o.bytes%8||o.offset+o.bytes>write->bytes)throw std::runtime_error("mapped output");
                if(group->kind==GroupKind::split){
                    const auto& sl=group->slices.at(o.part);
                    if(o.offset!=sl.begin*8||o.bytes!=sl.count*8)throw std::runtime_error("mapped split extent");
                }
                auto& dst=backing.at(o.version);
                for(size_t j=o.offset/8;j<(o.offset+o.bytes)/8;++j)dst[j]=src[j]+(group->kind==GroupKind::chain?2:1);
            }
        };
        std::vector<CpuImplementation> bodies;
        for(Id impl:{1,7,8,9})bodies.push_back({impl,[execute,impl](int,std::span<const DataAccess> a,std::span<const std::byte>){execute(impl,a);}});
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
        uint64_t delta=k.first.object==1?0:k.first.object==3?2:1;
        for(size_t j=0;j<4;++j)need(v[j]==(k.first.object==5?2*input[j]+3:input[j]+delta),"independent byte oracle");
        ++retired;
    }
    void finish()override{completed=cpu->stats().completed;need(completed==expected.steps.size()&&retired==backing.size()&&!cpu->stats().failed,"actual completion");cpu.reset();}
    bool abort()noexcept override{cpu.reset();return true;}
};
}
int main(int argc,char** argv){try{
    need(argc==3,"group_real calibration.yuv holdout.yuv");
    auto host=discover_host(1);HostPolicy hp{};hp.reserve_bytes=8ULL*1024*1024*1024;
    hp.ceilings[Resource::host_bytes]=32*1024*1024;hp.ceilings[Resource::cpu_lanes]=2;
    hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=8;
    auto p=admit_host(host,hp);need(p.cpu_ids.size()==2,"actual two worker admission");
    constexpr uint64_t control=8*1024*1024;
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,2,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,65536,64}}};
    HardwareProfileView hw{1,host,p,hd,hs,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=16;
    Capability cap{10,1,10,1,DeviceKind::cpu,1,8,true,true,true,c};
    Credits sum=c;for(auto& v:sum.v)v*=2;
    Capability chain_cap{20,7,20,1,DeviceKind::cpu,8,8,false,false,false,sum};
    Capability batch_cap{21,8,21,1,DeviceKind::cpu,8,8,false,false,false,sum};
    Capability split_cap{22,9,22,1,DeviceKind::cpu,4,4,false,false,false,sum};
    std::array<Capability,1> caps{cap};
    std::array<RegisteredVariant,4> variants{{{cap,{},ReaderProofMode::terminal},{chain_cap,{},ReaderProofMode::terminal},{batch_cap,{},ReaderProofMode::terminal},{split_cap,{},ReaderProofMode::terminal}}};
    size_t runs=0,proofs=0,retired=0,comparisons=0;
    for(bool join:{false,true}){
    DataVersion in{1,1,1},mid{1,2,1},out{1,3,1},side{1,4,1},final{1,5,1};
    std::array<DeclaredVersion,4> vs{{{in,32,VersionOrigin::external,false,true},
        {mid,32,VersionOrigin::produced,false,true},{out,32,VersionOrigin::produced,false,true},{side,32,VersionOrigin::produced,false,true}}};
    std::array<DataAccess,2> a{{{in,0,32,false},{mid,0,32,true}}},b{{{mid,0,32,false},{out,0,32,true}}},d{{{in,0,32,false},{side,0,32,true}}};
    std::array<TaskDeclaration,3> ts{{{{1,10,0,0,{},a,4},10,caps},{{2,10,0,0,{},b,4},10,caps},{{3,10,0,0,{},d,4},10,caps}}};
    std::vector<DeclaredVersion> declarations(vs.begin(),vs.end());
    std::vector<TaskDeclaration> tasks(ts.begin(),ts.end());
    std::array<DataAccess,3> j{{{out,0,32,false},{side,0,32,false},{final,0,32,true}}};
    if(join){declarations.push_back({final,32,VersionOrigin::produced,false,true});tasks.push_back({{4,10,0,0,{},j,4},10,caps});}
    auto gen=generate_semantic_graph({declarations,tasks,{}});need(bool(gen.graph),"graph");
    auto& g=*gen.graph;
    std::array<GroupMember,2> chain_members{{{1,cap},{2,cap}}},batch_members{{{1,cap},{3,cap}}};
    std::array<GroupMember,1> split_members{{{1,cap}}};
    std::array<DataVersion,1> hidden{mid};std::array<WorkSlice,2> slices{{{0,2},{2,2}}};
    GroupProposal chain{7,GroupKind::chain,chain_members,{},hidden,{sum,{},{}}};
    GroupProposal batch{8,GroupKind::batch,batch_members,{},{},{sum,{},{}}};
    GroupProposal split{9,GroupKind::split,split_members,slices,{},{sum,{},{}}};
    std::array<SemanticNode,2> cn{g.nodes[0],g.nodes[1]},bn{g.nodes[0],g.nodes[2]};
    std::array<SemanticNode,1> sn{g.nodes[0]};
    std::array<DeclaredVersion,3> cv{vs[0],vs[1],vs[2]},bv{vs[0],vs[1],vs[3]};
    std::array<DeclaredVersion,2> sv{vs[0],vs[1]};
    std::array<RegisteredGroup,3> groups{{{9,90,split,sn,sv,1,1},{7,70,chain,cn,cv,1,1},{8,80,batch,bn,bv,1,1}}};
    std::array<GroupOutput,1> co{{{2,0,out,0,32}}};
    std::array<GroupOutput,2> bo{{{1,0,mid,0,32},{3,0,side,0,32}}},so{{{1,0,mid,0,16},{1,1,mid,16,16}}};
    std::array<GroupImplementation,3> impl{{{7,70,7,co},{8,80,8,bo},{9,90,9,so}}};
    auto logical=generate_logical_alternatives(g,hw,variants,groups,impl);
    need(logical.alternatives.size()==3,"all logical candidates");
    std::array<RegisteredGroupRoute,3> bindings{{{7,70,chain_cap,8},{8,80,batch_cap,8},{9,90,split_cap,4}}};
    auto key=[&](Capability v,uint64_t items){CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=1;k.toolchain=k.driver=k.provider=1;
        k.operation=v.operation;k.implementation=v.implementation;k.equivalence=v.equivalence;k.device=v.device;
        k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;k.work_units=items;k.batch=1;k.workers=v.resources[Resource::cpu_lanes];k.slots=0;k.link=0;k.bytes=0;return k;};
    auto q=[](CostEvidenceKey k){return CostQuery{k,1,1,1,CostWindowKind::route_service};};
    auto k=key(cap,4),kc=key(chain_cap,8),kb=key(batch_cap,8),ks=key(split_cap,4);
    std::vector<RouteCostQuery> queries{{1,q(k)},{2,q(k)},{3,q(k)}};
    if(join)queries.push_back({4,q(k)});
    std::array<ConservativeCost,4> policies{{{k,1,1,CostWindowKind::route_service,100},
        {kc,1,7,CostWindowKind::route_service,60},{kb,1,8,CostWindowKind::route_service,70},{ks,1,9,CostWindowKind::route_service,50}}};
    std::array<InitialReplica,1> loc{{{in,1}}};
    std::array<GroupCostQuery,3> group_queries{{{7,q(kc)},{8,q(kb)},{9,q(ks)}}};
    for(int region=1;region<=2;++region){
        std::ifstream f(argv[region],std::ios::binary);
        for(size_t sample=0;sample<4;++sample){
            Vec input{};f.read(reinterpret_cast<char*>(input.data()),sizeof(input));need(bool(f),"real media extent");
            for(Id desired:{0,7,8,9}){
                for(size_t i=1;i<4;++i)policies[i].upper_ns=10000;
                if(desired)policies[desired-6].upper_ns=1;
                OptimizationInput iq{};iq.variants=variants;iq.groups=groups;iq.mappings=impl;iq.bindings=bindings;
                iq.replicas=loc;iq.queries=queries;iq.group_queries=group_queries;iq.fallback=policies;iq.control_bytes=control;
                std::array<SearchScope,1> scopes{{{0,1,queries,group_queries,{},{},{},policies}}};
                auto portfolio=search_portfolio(g,hw,iq,scopes,{});
                need(portfolio.status==SearchStatus::valid&&portfolio.selected,"search candidate selected");
                const auto& chosen=portfolio.candidates[*portfolio.selected];
                need(chosen.rule==desired&&chosen.scope==0,"contextual selection");
                const GroupPhysicalResult* group=nullptr;
                if(desired){
                    auto& results=portfolio.scopes[0].optimization.registered.groups;
                    auto it=std::find_if(results.begin(),results.end(),[&](const auto& x){return x.rule==desired;});
                    need(it!=results.end()&&chosen.transform==SearchTransform::registered_group,"registered group retained");group=&*it;
                }else need(chosen.transform==SearchTransform::identity,"baseline retained");
                const auto* selected=portfolio.physical(*portfolio.selected);need(selected,"owning physical candidate");
                const auto& physical=*selected;
                Backend backend(input,group,physical.plan);
                auto stats=execute_device_plan_checked(physical.request->execution_view(),physical.request->control_bytes(),physical.plan,backend,false,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier);
                need(stats.proofs==physical.plan.steps.size()&&stats.proofs==backend.completed&&stats.terminal==Credits{},"actual proof and ledger");
                ++runs;proofs+=stats.proofs;retired+=stats.retired;if(desired)++comparisons;
            }
        }
    }
    }
    need(runs==64&&proofs==192&&comparisons==48,"actual counts");
    need(swap_quiet(host,discover_host(2)),"swap quiet");
    std::cout<<"{\"runs\":"<<runs<<",\"comparisons\":"<<comparisons<<",\"proofs\":"<<proofs<<",\"retired\":"<<retired<<",\"exact\":true,\"terminal_zero\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

#include "gav1/cpu_raster.hpp"
#include "hetero/optimization.hpp"
#include <algorithm>
#include <set>
#include <stdexcept>
namespace gav1 {
using namespace hetero;
namespace {
constexpr uint64_t control=192ULL*1024*1024,host_cap=256ULL*1024*1024;
void need(bool ok,const char* s){if(!ok)throw std::runtime_error(s);}
struct Immediate final:CompletionEvent {
    explicit Immediate(const Operation& op):CompletionEvent(op){}
    EventStatus poll()override{return EventStatus::complete;}
    bool quiesce()noexcept override{return true;}
};
struct OwnerBackend final:DevicePlanBackend {
    const InterFrontier& frontier;
    const SemanticGraph& graph;
    const std::map<DataVersion,DataVersion>& original;
    std::span<const Id> ids;
    bool inject,launched{},stopped{};
    Id faulted_task{};
    size_t normative{};
    std::map<DataVersion,CodecBytes> live;
    std::set<Id> computed,ordered;
    Id last_sequence{};
    size_t retired{};
    OwnerBackend(const InterFrontier& f,const SemanticGraph& g,const std::map<DataVersion,DataVersion>& mapping,std::span<const Id> i,bool fault):frontier(f),graph(g),original(mapping),ids(i),inject(fault){}
    const SemanticNode& node(Id id)const{
        auto it=std::find_if(graph.nodes.begin(),graph.nodes.end(),[&](auto& n){return n.task==id;});
        need(it!=graph.nodes.end(),"physical task identity");return *it;
    }
    Credits prepare(const PlanRequest& req,const ExecutionPlan& plan)override{
        need(live.empty()&&!stopped&&req.data.size()==frontier.bindings.size(),"resident extent");
        Credits actual{};
        for(auto& d:req.data){
            auto it=std::find_if(frontier.bindings.begin(),frontier.bindings.end(),[&](auto& b){return Id(b.role)+1==original.at(d.version).object;});
            need(it!=frontier.bindings.end()&&!it->writer&&!it->output&&it->input.data()&&it->input.size()==d.bytes&&it->bytes==d.bytes&&
                d.initial_locations.size()==1&&d.initial_locations[0]==1,"actual borrowed host replica");
            auto x=it->input;
            for(auto& [v,b]:live){(void)v;auto a0=reinterpret_cast<uintptr_t>(x.data()),b0=reinterpret_cast<uintptr_t>(b.data());
                need(a0<=b0?b0-a0>=x.size():a0-b0>=b.size(),"nonalias host replica");}
            need(live.emplace(d.version,x).second,"unique replica");
            actual[Resource::host_bytes]+=x.size();
        }
        need(actual==plan.resident,"actual resident charge");return actual;
    }
    bool available(const PlanStep&)const override{return !stopped;}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> accesses)override{
        need(!stopped&&s.device==1&&s.kind!=StepKind::transfer,"CPU-only route");
        const auto& n=node(s.task);
        need(accesses.size()==n.accesses.size(),"actual access count");
        for(size_t j=0;j<accesses.size();++j){
            const auto& a=accesses[j];const auto& b=n.accesses[j];
            need(a.data==b.data&&a.offset==b.offset&&a.bytes==b.bytes&&a.write==b.write&&!a.write&&
                !a.offset&&live.at(a.data).size()==a.bytes,"live exact read binding");
        }
        auto it=std::find(ids.begin(),ids.end(),s.task);
        need(it!=ids.end(),"owner work identity");
        const auto& task=frontier.tasks[size_t(it-ids.begin())];
        if(s.kind==StepKind::compute){
            need(s.implementation==7101+Id(task.stage)&&!computed.contains(s.task),"registered actual owner body");
            task.run(); // actual native numerical or combined RD/context body
            need(computed.insert(s.task).second,"once-only actual body");
            launched=true;
            if(inject&&(!frontier.split_rd||task.stage==InterStage::rd_context)){
                faulted_task=s.task;
                throw std::runtime_error(frontier.split_rd?"actual selected RD pre-commit fault":"actual owner post-compute fault");
            }
        }else{
            need(n.commit_domain&&computed.contains(s.task)&&n.sequence>last_sequence&&
                !ordered.contains(s.task),"ordered owner commit");
            if(frontier.split_rd){
                need(task.stage==InterStage::rd_context&&bool(task.commit),"actual selected RD commit body");
                task.commit();++normative;
            }else need(!task.commit,"combined effect receipt only");
            ordered.insert(s.task);last_sequence=n.sequence;
        }
        return std::make_unique<Immediate>(op); // only after actual body/receipt
    }
    void retire(ReplicaKey k)override{
        need(k.second==1&&live.erase(k.first)==1,"retire borrowed lease");++retired;
    }
    void finish()override{
        need(live.empty()&&computed.size()==ids.size()&&
            ordered.size()==size_t(std::count_if(graph.nodes.begin(),graph.nodes.end(),[](auto& n){return n.commit_domain!=0;})),"actual owner terminal");
        stopped=true;
    }
    bool abort()noexcept override{live.clear();stopped=true;return true;} // synchronous, no outstanding worker or device operation
};
}
CpuWindowReceipt execute_cpu_raster(const SemanticWindow& window,const InterFrontier& f,std::span<const Id> ids,
    const HostSnapshot& host,const ResourceProfile& profile,bool inject){
    const auto& source=window.graph;
    // The executor requires sealed-ephemeral versions. Do NOT change
    // that flag on the original persistent content identities. Declare
    // a separate bounded, read-only window lease namespace, with a
    // bijective provenance map to the actual original immutable backing.
    // No byte copy, mutation, simultaneous alias or owner reclamation.
    need(source.aliases.empty()&&source.versions.size()==f.bindings.size(),"lease projection scope");
    std::map<DataVersion,DataVersion> original;
    std::map<DataVersion,DataVersion> lease;
    std::vector<DeclaredVersion> versions;
    for(auto& v:source.versions){
        need(v.origin==VersionOrigin::external&&!v.observable&&!v.sealed_ephemeral&&v.id.object<=12,"persistent raster read");
        DataVersion id{v.id.session,1000+v.id.object,window.generation};
        need(original.emplace(id,v.id).second&&lease.emplace(v.id,id).second,"one-to-one read lease");
        versions.push_back({id,v.bytes,VersionOrigin::external,false,true});
    }
    auto nodes=source.nodes;
    std::vector<TaskDeclaration> declarations;
    for(auto& n:nodes){
        for(auto& a:n.accesses){need(!a.write,"lease is read only");a.data=lease.at(a.data);}
        declarations.push_back(n.declaration());
    }
    auto projected=generate_semantic_graph({versions,declarations,{}});
    need(projected.graph&&projected.graph->edges==source.edges&&projected.graph->topological_order==source.topological_order,"exact dependency-preserving lease projection");
    const auto& g=*projected.graph;
    need(window.generation&&window.required_predecessor+1==window.generation&&ids.size()==f.tasks.size()&&
        g.nodes.size()==ids.size()&&!ids.empty()&&!f.finalization&&
        profile.cpu_ids.size()==1&&profile.admitted[Resource::host_bytes]==host_cap&&!profile.gpu_admitted,"CPU raster scope");
    for(auto& t:f.tasks)need(t.stage==InterStage::numeric||t.stage==InterStage::intra_rd||t.stage==InterStage::rd_context,"explicit raster scope");
    std::array<HardwareDevice,1> devices{{{1,1,DeviceKind::cpu,true,1,{}}}};
    std::array<HardwareStorage,1> storage{{{1,Location::host,64ULL*1024*1024,1}}};
    HardwareProfileView hw{7201,host,profile,devices,storage,{}};
    std::vector<RegisteredVariant> registry;
    std::vector<InitialReplica> replicas;
    std::vector<RouteCostQuery> queries;
    std::vector<CommitCostQuery> commit_queries;
    std::vector<ConservativeCost> prices;
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Capability receipt{7199,7199,7199,1,DeviceKind::cpu,1,1,false,false,false,c};
    std::array<RegisteredCommit,1> commits{{{1,receipt}}};
    registry.push_back({receipt,{},ReaderProofMode::terminal});
    auto query=[&](const Capability& cap,uint64_t items){
        CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=hw.hardware_identity;
        k.toolchain=k.driver=k.provider=7201;k.operation=cap.operation;k.implementation=cap.implementation;
        k.equivalence=cap.equivalence;k.device=cap.device;k.shape=f.source_bytes[0];k.precision=8;
        k.layout=k.residency=k.pressure=k.protocol=7201;k.work_units=items;k.batch=k.workers=1;k.slots=k.link=k.bytes=0;
        if(std::none_of(prices.begin(),prices.end(),[&](auto& p){return p.key==k;}))
            prices.push_back({k,profile.snapshot,Id(720100+prices.size()),CostWindowKind::route_service,100000000});
        return CostQuery{k,profile.snapshot,7201,7201,CostWindowKind::route_service};
    };
    for(auto& v:g.versions){need(v.origin==VersionOrigin::external&&!v.observable,"raster external only");replicas.push_back({v.id,1});}
    for(auto& n:g.nodes){
        need(n.capabilities.size()==1,"single owner capability");
        const auto& cap=n.capabilities[0];
        need(cap.kind==DeviceKind::cpu&&cap.device==1&&!cap.batch&&!cap.fuse&&!cap.split,"owner operation capability");
        if(std::none_of(registry.begin(),registry.end(),[&](auto& v){return same_capability(v.capability,cap);}))
            registry.push_back({cap,{},ReaderProofMode::terminal});
        queries.push_back({n.task,query(cap,n.work_items)});
        if(n.commit_domain){need(n.commit_domain==1&&n.work_items==1,"ordered scope");commit_queries.push_back({n.task,query(receipt,1)});}
    }
    OptimizationInput input{};input.variants=registry;input.replicas=replicas;input.queries=queries;
    input.commits=commits;input.commit_queries=commit_queries;input.fallback=prices;input.control_bytes=control;
    auto optimized=optimize_frontier(g,hw,input);
    need(optimized.registered.selected==std::optional<Id>(0)&&optimized.registered.baseline.status==PhysicalStatus::valid&&
        optimized.edges.status==EdgeRewriteStatus::valid&&!optimized.select_edges&&optimized.edges.certificates.empty()&&
        optimized.baseline_path.valid,"generic certified no-change identity");
    // The original raster is genuinely read-only: verify its no-change
    // certificate rather than inventing a removable dependency.
    need(optimized.edges.candidate && verify_edge_rewrite(g,optimized.edges,hw,registry),"actual original identity verification");
    const auto& physical=optimized.registered.baseline;
    OwnerBackend backend(f,g,original,ids,inject);
    try{
        auto stats=execute_generated_plan(physical,backend,true,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier);
        need(stats.computes==ids.size()&&stats.commits==backend.ordered.size()&&!stats.transfers&&
            stats.proofs==stats.computes+stats.commits&&stats.retired==backend.retired&&stats.terminal==Credits{}&&backend.stopped,"actual checked terminal");
        return {window.generation,stats.computes,stats.commits,stats.proofs,stats.retired,stats.resident[Resource::host_bytes],stats.estimated_ns,stats.wall_ns,optimized.edges.certificates.size(),backend.normative,1};
    }catch(...){
        if(inject)need(backend.launched&&backend.faulted_task&&backend.stopped&&backend.live.empty()&&
            !backend.ordered.contains(backend.faulted_task)&&(!f.split_rd||backend.normative==0),"actual synchronous fault quiescence");
        throw;
    }
}
}

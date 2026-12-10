#include "hetero/planner.hpp"
#include "hetero/host_profile.hpp"
#include <algorithm>
#include <chrono>
#include <fstream>
#include <iostream>
#include <iterator>
#include <set>
#include <stdexcept>
using namespace hetero;
using U=uint64_t;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
Credits credits(U cpu=0,U host=0,U device=0){
    Credits c{};c[Resource::cpu_lanes]=cpu;c[Resource::host_bytes]=host;c[Resource::device_bytes]=device;
    c[Resource::task_slots]=c[Resource::event_slots]=1;return c;
}
Variant variant(Id op,Id impl,Id device,DeviceKind kind,U ns,U cpu=0,Id eq=77){
    return {{op,impl,eq,device,kind,1,4096,false,false,false,credits(cpu,64,kind==DeviceKind::cuda?128:0)},{ns,CostKind::conservative}};
}
struct World{
    ResourceProfile p;
    std::array<PlanStorage,2> stores{{{1,Location::host,1024*1024},{2,Location::device,1024*1024}}};
    std::array<PlanDevice,3> devices{{{1,DeviceKind::cpu,1,1},{2,DeviceKind::cuda,2,1},{3,DeviceKind::dma,1,1}}};
    std::array<PlanLink,2> links{{{1,2,3,1000,5000,CostKind::conservative},{2,1,3,1000,5000,CostKind::conservative}}};
    World(){
        p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::cpu_lanes]=1;
        p.admitted[Resource::host_bytes]=1024*1024;p.admitted[Resource::device_bytes]=1024*1024;
        p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=4;
    }
    PlanRequest request(std::span<const PlanData> data,std::span<const PlanTask> tasks)const{
        return {p,1,devices,stores,data,links,tasks,{}};
    }
};
struct Descriptor{
    std::vector<Dependency> dependencies;
    std::vector<DataAccess> accesses;
    std::vector<Variant> variants;
};
struct Fixture{
    std::vector<Descriptor> owned;
    std::vector<PlanTask> tasks;
    std::vector<PlanData> data;
    std::array<Id,1> host{{1}};
    explicit Fixture(size_t groups):owned(2*groups){tasks.reserve(2*groups);data.reserve(4*groups);}
    void add(size_t group,U n){
        auto i=group*2;
        DataVersion source{1,4*group+1,1},pred{1,4*group+2,1},scores{1,4*group+3,1},selected{1,4*group+4,1};
        data.push_back({source,n,host});data.push_back({pred,n,host});
        data.push_back({scores,2*(8+n),{},true});data.push_back({selected,n,{}});
        auto& a=owned[i];a.accesses={{source,0,n,false},{pred,0,n,false},{scores,0,2*(8+n),true}};
        a.variants={variant(1,11,1,DeviceKind::cpu,n*12,1),variant(1,12,2,DeviceKind::cuda,n*3)};
        tasks.push_back({{i+1,1,0,0,a.dependencies,a.accesses,n},77,a.variants,{}});
        auto& b=owned[i+1];b.dependencies={{i+1,DependencyKind::published}};
        b.accesses={{scores,0,2*(8+n),false},{selected,0,n,true}};
        b.variants={variant(2,21,1,DeviceKind::cpu,n*2,1)};
        tasks.push_back({{i+2,2,9,group+1,b.dependencies,b.accesses,n},77,b.variants,{2000,CostKind::conservative}});
    }
};
struct Counts{size_t cpu{},gpu{},transfer{},commit{};U bytes{};};
// Test-side independent replay: reconstruct availability and active
// credits from emitted plan steps. It does not call planner internals.
Counts verify(const PlanRequest& r,const ExecutionPlan& p){
    need(p.status==PlanStatus::ok&&!p.steps.empty(),"plan result");
    std::map<Id,const PlanTask*> tasks;for(auto& t:r.tasks)tasks[t.semantic.task]=&t;
    std::map<Id,const PlanDevice*> dev;for(auto& d:r.devices)dev[d.id]=&d;
    std::map<Id,const PlanStorage*> storage;for(auto& d:r.storage)storage[d.id]=&d;
    std::map<DataVersion,const PlanData*> data;for(auto& d:r.data)data[d.version]=&d;
    std::map<std::pair<DataVersion,Id>,U> ready;
    for(auto& b:r.data)for(auto loc:b.initial_locations)ready[{b.version,loc}]=0;
    std::map<Id,U> computed,committed;
    std::map<Id,size_t> compute_step,commit_step,last_domain_step;
    std::map<std::pair<DataVersion,Id>,size_t> replica_step;
    std::vector<std::set<size_t>> ancestors(p.steps.size());
    auto depends=[&](size_t current,size_t prior){need(ancestors[current].contains(prior),"actual dependency edge missing");};
    auto depends_replica=[&](size_t i,DataVersion v,Id loc){
        auto it=replica_step.find({v,loc});
        if(it!=replica_step.end())depends(i,it->second);
    };
    std::map<Id,std::pair<U,U>> last_commit;
    U end=0;Counts counts;
    for(size_t i=0;i<p.steps.size();i++){
        auto& s=p.steps[i];need(s.end_ns>s.start_ns,"nonempty interval");end=std::max(end,s.end_ns);
        need(dev.contains(s.device)&&s.charge.valid(),"step identity");
        auto& d=*dev.at(s.device);need(d.kind==DeviceKind::cpu||r.profile.gpu_admitted,"authority");
        for(auto pred:s.predecessors){
            need(pred<i&&p.steps[pred].end_ns<=s.start_ns,"step dependency");
            ancestors[i].insert(pred);ancestors[i].insert(ancestors[pred].begin(),ancestors[pred].end());
        }
        auto& t=*tasks.at(s.task);
        if(s.kind==StepKind::transfer){
            ++counts.transfer;counts.bytes+=s.bytes;
            need(d.kind==DeviceKind::dma&&data.at(s.version)->bytes==s.bytes&&ready.contains({s.version,s.from})&&ready.at({s.version,s.from})<=s.start_ns&&!ready.contains({s.version,s.to}),"transfer availability");
            auto it=std::find_if(r.links.begin(),r.links.end(),[&](auto l){return l.from==s.from&&l.to==s.to&&l.engine==s.device;});
            need(it!=r.links.end()&&it->cost_kind!=CostKind::unknown,"transfer route");
            need(s.end_ns-s.start_ns==it->latency_ns+(s.bytes/it->bytes_per_us+(s.bytes%it->bytes_per_us!=0))*1000,"transfer duration");
            depends_replica(i,s.version,s.from);
            ready[{s.version,s.to}]=s.end_ns;replica_step[{s.version,s.to}]=i;
        }else if(s.kind==StepKind::compute){
            need(!computed.contains(s.task),"single semantic execution");
            if(d.kind==DeviceKind::cpu)++counts.cpu;else if(d.kind==DeviceKind::cuda)++counts.gpu;else need(false,"compute kind");
            auto it=std::find_if(t.variants.begin(),t.variants.end(),[&](auto v){return v.capability.device==s.device&&v.capability.implementation==s.implementation;});
            need(it!=t.variants.end()&&it->capability.equivalence==t.equivalence&&it->cost.kind!=CostKind::unknown&&s.charge==it->capability.resources&&s.end_ns-s.start_ns==it->cost.ns,"legal exact variant");
            for(auto dep:t.semantic.dependencies){
                auto& times=dep.kind==DependencyKind::committed?committed:computed;
                auto& indices=dep.kind==DependencyKind::committed?commit_step:compute_step;
                need(times.contains(dep.task)&&times.at(dep.task)<=s.start_ns,"semantic dependency");
                depends(i,indices.at(dep.task));
            }
            for(auto a:t.semantic.accesses)if(!a.write){
                need(ready.contains({a.data,d.storage})&&ready.at({a.data,d.storage})<=s.start_ns,"input replica before actual compute");
                depends_replica(i,a.data,d.storage);
            }
            for(auto a:t.semantic.accesses)if(a.write){need(!ready.contains({a.data,d.storage}),"immutable result");ready[{a.data,d.storage}]=s.end_ns;replica_step[{a.data,d.storage}]=i;}
            computed[s.task]=s.end_ns;compute_step[s.task]=i;
            if(!t.semantic.commit_domain){committed[s.task]=s.end_ns;commit_step[s.task]=i;}
        }else{
            ++counts.commit;need(t.semantic.commit_domain&&s.device==r.commit_device&&computed.contains(s.task)&&computed.at(s.task)<=s.start_ns&&!committed.contains(s.task),"commit after compute");
            need(s.end_ns-s.start_ns==t.commit_cost.ns,"commit cost");
            depends(i,compute_step.at(s.task));
            for(auto a:t.semantic.accesses){
                need(ready.contains({a.data,d.storage})&&ready.at({a.data,d.storage})<=s.start_ns,
                    "commit data physically planned at host");
                depends_replica(i,a.data,d.storage);
            }
            if(last_commit.contains(t.semantic.commit_domain)){auto [seq,when]=last_commit.at(t.semantic.commit_domain);need(seq<t.semantic.sequence&&when<=s.start_ns,"ordered commit domain");depends(i,last_domain_step.at(t.semantic.commit_domain));}
            last_commit[t.semantic.commit_domain]={t.semantic.sequence,s.end_ns};last_domain_step[t.semantic.commit_domain]=i;committed[s.task]=s.end_ns;commit_step[s.task]=i;
        }
    }
    need(computed.size()==tasks.size()&&committed.size()==tasks.size()&&end==p.estimated_ns,"all semantic work");
    // Derive expected retirement sets from the emitted graph and the
    // original semantic graph, independently of planner retirement code.
    std::map<std::pair<DataVersion,Id>,std::set<size_t>> expected;
    for(auto& [key,time]:ready){(void)time;if(data.at(key.first)->sealed_ephemeral)expected[key];}
    for(size_t i=0;i<p.steps.size();i++){
        auto& s=p.steps[i];auto& t=*tasks.at(s.task);
        if(s.kind==StepKind::transfer){
            for(Id loc:{s.from,s.to}){auto it=expected.find({s.version,loc});if(it!=expected.end())it->second.insert(i);}
        }else{
            for(auto a:t.semantic.accesses){
                auto it=expected.find({a.data,dev.at(s.device)->storage});
                if(it!=expected.end())it->second.insert(i);
                if(s.kind==StepKind::commit||(!t.semantic.commit_domain&&s.kind==StepKind::compute))
                    for(auto& [key,steps]:expected)if(key.first==a.data)steps.insert(i);
            }
        }
    }
    need(p.retirements.size()==expected.size(),"retirement count");
    for(auto& retire:p.retirements){
        auto it=expected.find({retire.version,retire.storage});
        need(it!=expected.end()&&std::vector<size_t>(it->second.begin(),it->second.end())==retire.after,
             "every actual completion/commit required before retirement");
        expected.erase(it);
    }
    need(expected.empty(),"no missing retirement");
    // Independently account each epoch: no speculative release from time
    // alone. All storage remains reserved throughout its epoch.
    std::set<std::pair<DataVersion,Id>> live;
    for(auto& b:r.data)for(auto loc:b.initial_locations)live.emplace(b.version,loc);
    std::map<std::pair<DataVersion,Id>,std::vector<size_t>> retire_after;
    for(auto& x:p.retirements)retire_after.emplace(std::make_pair(x.version,x.storage),x.after);
    std::set<std::pair<DataVersion,Id>> released;
    Credits peak{};size_t cursor=0;
    std::set<size_t> prior_terminal;
    need(!p.epochs.empty(),"epoch coverage");
    for(auto& e:p.epochs){
        need(e.first_step==cursor&&e.first_step<e.end_step&&e.end_step<=p.steps.size(),"epoch range");
        std::set<size_t> terminal;
        size_t semantic=0;
        for(size_t i=e.first_step;i<e.end_step;i++){
            auto& s=p.steps[i];auto& t=*tasks.at(s.task);auto loc=dev.at(s.device)->storage;
            for(auto pred:prior_terminal)depends(i,pred);
            terminal.insert(i);
            for(auto pred:s.predecessors)if(pred>=e.first_step)terminal.erase(pred);
            if(s.kind==StepKind::transfer){
                need(live.contains({s.version,s.from})&&live.emplace(s.version,s.to).second,"live DMA replicas");
            }else if(s.kind==StepKind::compute){
                ++semantic;
                for(auto a:t.semantic.accesses){
                    if(a.write)need(live.emplace(a.data,loc).second,"live output allocation");
                    else need(live.contains({a.data,loc}),"no read of retired replica");
                }
            }else for(auto a:t.semantic.accesses)need(live.contains({a.data,loc}),"no commit of retired replica");
        }
        if(r.limits.epoch_tasks)need(semantic<=r.limits.epoch_tasks,"epoch task bound");
        Credits resident{};std::map<Id,U> location_bytes;
        for(auto [v,loc]:live){
            auto bytes=data.at(v)->bytes;location_bytes[loc]+=bytes;
            auto kind=storage.at(loc)->location;
            resident[kind==Location::device?Resource::device_bytes:Resource::host_bytes]+=bytes;
            if(kind==Location::pinned)resident[Resource::pinned_bytes]+=bytes;
        }
        for(auto [loc,bytes]:location_bytes)need(bytes<=storage.at(loc)->bytes,"epoch storage cap");
        need(resident==e.resident,"epoch replica reservation");
        for(size_t k=0;k<peak.v.size();k++)peak.v[k]=std::max(peak.v[k],resident.v[k]);
        for(size_t i=e.first_step;i<e.end_step;i++){
            Credits active=resident;std::map<Id,U> lanes;
            for(auto& s:p.steps)if(s.start_ns<=p.steps[i].start_ns&&p.steps[i].start_ns<s.end_ns){
                for(size_t k=0;k<active.v.size();k++){need(active.v[k]<=UINT64_MAX-s.charge.v[k],"overflow");active.v[k]+=s.charge.v[k];}
                lanes[s.device]+=dev.at(s.device)->kind==DeviceKind::cpu?s.charge[Resource::cpu_lanes]:1;
            }
            for(size_t k=0;k<active.v.size();k++)need(active.v[k]<=r.profile.admitted.v[k],"global epoch capacity");
            for(auto [id,n]:lanes)need(n<=dev.at(id)->lanes,"local lanes");
        }
        // A sealed version must have no obligation beyond the boundary.
        // Includes commit on a different replica, not just local readers.
        std::set<std::pair<DataVersion,Id>> due;
        for(auto key:live){
            auto it=retire_after.find(key);
            if(it!=retire_after.end()&&std::all_of(it->second.begin(),it->second.end(),
                 [&](size_t n){return n<e.end_step;}))due.insert(key);
        }
        need(std::set<std::pair<DataVersion,Id>>(e.release.begin(),e.release.end())==due&&e.release.size()==due.size(),"exact proof-gated retirements");
        for(auto key:e.release){need(live.erase(key)==1&&released.insert(key).second,"retire once");}
        cursor=e.end_step;prior_terminal=std::move(terminal);
    }
    need(cursor==p.steps.size()&&peak==p.resident&&released.size()==p.retirements.size(),"complete epoch accounting");
    return counts;
}
void same(const ExecutionPlan& a,const ExecutionPlan& b){
    need(a.status==b.status&&a.estimated_ns==b.estimated_ns&&a.resident==b.resident&&a.attempts==b.attempts&&a.steps.size()==b.steps.size()&&a.retirements==b.retirements&&a.epochs==b.epochs,"deterministic summary");
    for(size_t i=0;i<a.steps.size();i++){auto& x=a.steps[i];auto& y=b.steps[i];
        need(x.kind==y.kind&&x.task==y.task&&x.device==y.device&&x.implementation==y.implementation&&x.start_ns==y.start_ns&&x.end_ns==y.end_ns&&x.charge==y.charge&&x.predecessors==y.predecessors&&x.version==y.version&&x.from==y.from&&x.to==y.to&&x.bytes==y.bytes,"deterministic step");
    }
}
void expect(const PlanRequest& r,PlanStatus status){auto p=generate_plan(r);need(p.status==status&&p.steps.empty()&&p.epochs.empty()&&p.retirements.empty(),"negative plan must not expose partial work");}
int main(int argc,char** argv){try{
    need(argc==2,"usage: planner_real pinned-numeric-oracle.bin");
    std::ifstream f(argv[1],std::ios::binary);need(bool(f),"actual oracle input");
    std::vector<unsigned char> oracle{std::istreambuf_iterator<char>(f),{}};
    need(oracle.size()==49344,"actual archived numeric oracle size");
    // Same 12 actual TX64/TX32 groups and two candidates per group as
    // the frozen independent R4/R01 numeric reference. Read each
    // summary and pixel payload to establish exact descriptor size.
    Fixture fixture(12);size_t offset=0;U sse_checksum=0;
    for(size_t i=0;i<12;i++){
        U n=i%3?1024:4096;
        for(unsigned j=0;j<2;j++){need(offset+8+n<=oracle.size(),"oracle shape");U sse=0;for(unsigned k=0;k<8;k++)sse|=U(oracle[offset+k])<<(8*k);sse_checksum+=sse;offset+=8+n;}
        fixture.add(i,n);
    }
    need(offset==oracle.size(),"complete actual descriptors");
    World mixed;auto r=mixed.request(fixture.data,fixture.tasks);
    auto t0=std::chrono::steady_clock::now();auto a=generate_plan(r);auto t1=std::chrono::steady_clock::now();
    auto mc=verify(r,a);same(a,generate_plan(r));need(mc.gpu&&mc.cpu&&mc.transfer&&mc.commit==12,"mixed plan");
    World cpu;cpu.p.gpu_admitted=false;cpu.p.admitted[Resource::device_bytes]=0;
    auto cr=cpu.request(fixture.data,fixture.tasks);auto b=generate_plan(cr);auto cc=verify(cr,b);
    need(cc.cpu==24&&!cc.gpu&&!cc.transfer&&cc.commit==12,"CPU only");
    World tight;tight.p.admitted[Resource::device_bytes]=1;tight.stores[1].bytes=1;
    auto tr=tight.request(fixture.data,fixture.tasks);auto tp=generate_plan(tr);auto tc=verify(tr,tp);
    need(tc.cpu==24&&!tc.gpu&&!tc.transfer,"device capacity chooses legal CPU");
    World slow;for(auto& link:slow.links)link.latency_ns=10000000;
    auto sr=slow.request(fixture.data,fixture.tasks);auto sp=generate_plan(sr);auto sc=verify(sr,sp);
    need(!sc.gpu&&!sc.transfer,"transfer cost changes placement");
    auto preferred=sr;preferred.limits.placement=PlacementPolicy::prefer_cuda;
    auto gp=generate_plan(preferred);auto gc=verify(preferred,gp);same(gp,generate_plan(preferred));
    need(gc.gpu==12&&gc.cpu==12&&gc.transfer==36,"task GPU preference changes actual placement");
    auto preferred_cpu=r;preferred_cpu.limits.placement=PlacementPolicy::prefer_cpu;
    auto cp=generate_plan(preferred_cpu);auto pc=verify(preferred_cpu,cp);
    need(pc.cpu==24&&!pc.transfer,"task CPU preference remains selectable");
    auto minimal=r;minimal.limits.placement=PlacementPolicy::minimize_transfer;
    need(verify(minimal,generate_plan(minimal)).transfer==0,"explicit transfer minimization");
    auto fallback=tr;fallback.limits.placement=PlacementPolicy::prefer_cuda;
    auto fp=generate_plan(fallback);auto fc=verify(fallback,fp);
    need(fc.cpu==24&&!fc.gpu&&!fc.transfer,"GPU preference never overrides capacity");
    fallback=cr;fallback.limits.placement=PlacementPolicy::prefer_cuda;
    need(verify(fallback,generate_plan(fallback)).cpu==24,"GPU preference never overrides admission");
    auto invalid_policy=r;invalid_policy.limits.placement=static_cast<PlacementPolicy>(255);
    expect(invalid_policy,PlanStatus::invalid);
    Fixture chain(2);chain.add(0,1024);chain.add(1,1024);
    chain.owned[1].variants.push_back(variant(2,22,2,DeviceKind::cuda,1000000));
    chain.tasks[1].variants=chain.owned[1].variants;
    chain.tasks[1].semantic.commit_domain=0;chain.tasks[1].semantic.sequence=0;chain.tasks[1].commit_cost={};
    chain.owned[2].accesses[0].data=chain.data[3].version;
    chain.owned[2].dependencies={{2,DependencyKind::published}};
    chain.tasks[2].semantic.dependencies=chain.owned[2].dependencies;
    auto chain_req=mixed.request(chain.data,chain.tasks);chain_req.limits.placement=PlacementPolicy::prefer_cuda;
    auto gp_chain=generate_plan(chain_req);auto gc_chain=verify(chain_req,gp_chain);
    need(gc_chain.gpu==3&&gc_chain.cpu==1,"GPU local chain with mandatory CPU consumer");
    need(std::none_of(gp_chain.steps.begin(),gp_chain.steps.end(),[&](const PlanStep& s){
        return s.kind==StepKind::transfer&&(s.version==chain.data[2].version||s.version==chain.data[3].version);
    }),"GPU intermediate residency across multiple operations");
    auto budget=r;budget.limits.attempts=1;expect(budget,PlanStatus::budget_exhausted);
    budget=r;budget.limits.descriptors=1;expect(budget,PlanStatus::budget_exhausted);
    auto tiny=r;tiny.profile.admitted[Resource::host_bytes]=1;expect(tiny,PlanStatus::no_legal_plan);
    // A minimal actual-sized producer with only GPU implementation.
    Fixture one(1);one.add(0,4096);
    auto& v=one.owned[0].variants;v.erase(v.begin());one.tasks[0].variants=v;
    auto gpu_only=mixed.request(one.data,one.tasks);verify(gpu_only,generate_plan(gpu_only));
    auto no_route=gpu_only;no_route.links={};expect(no_route,PlanStatus::no_legal_plan);
    auto denied=gpu_only;denied.profile.gpu_admitted=false;expect(denied,PlanStatus::no_legal_plan);
    v[0].capability.equivalence=999;expect(gpu_only,PlanStatus::no_legal_plan);
    v[0].capability.equivalence=77;v[0].cost.kind=CostKind::unknown;expect(gpu_only,PlanStatus::no_legal_plan);
    v[0].cost.kind=CostKind::conservative;
    one.owned[0].dependencies={{2,DependencyKind::committed}};one.tasks[0].semantic.dependencies=one.owned[0].dependencies;
    expect(gpu_only,PlanStatus::invalid);
    one.owned[0].dependencies.clear();one.tasks[0].semantic.dependencies=one.owned[0].dependencies;
    one.owned[0].accesses[0].data={1,9999,1};expect(gpu_only,PlanStatus::invalid);
    // Check a multi-lane capability cannot fit a one-lane device even
    // when global CPU authority includes more lanes.
    Fixture lanes(1);lanes.add(0,1024);lanes.owned[0].variants.resize(1);
    lanes.owned[0].variants[0].capability.resources[Resource::cpu_lanes]=2;
    lanes.tasks[0].variants=lanes.owned[0].variants;
    World local;local.p.admitted[Resource::cpu_lanes]=2;
    expect(local.request(lanes.data,lanes.tasks),PlanStatus::no_legal_plan);
    // Force a GPU numeric output with a CPU commit in the same task.
    // The host commit must depend on an explicit D2H of the output.
    Fixture ordered(1);ordered.add(0,4096);
    ordered.owned[0].variants.erase(ordered.owned[0].variants.begin());
    ordered.tasks[0].variants=ordered.owned[0].variants;
    ordered.tasks[0].semantic.commit_domain=8;ordered.tasks[0].semantic.sequence=1;
    ordered.tasks[0].commit_cost={2000,CostKind::conservative};
    auto order_request=mixed.request(ordered.data,ordered.tasks);
    auto op=generate_plan(order_request);verify(order_request,op);
    size_t d2h=SIZE_MAX,commit=SIZE_MAX;
    for(size_t i=0;i<op.steps.size();++i){
        auto& step=op.steps[i];
        if(step.kind==StepKind::transfer&&step.version==ordered.data[2].version&&step.from==2&&step.to==1)d2h=i;
        if(step.kind==StepKind::commit&&step.task==1)commit=i;
    }
    need(d2h<commit&&commit<op.steps.size()&&std::find(op.steps[commit].predecessors.begin(),op.steps[commit].predecessors.end(),d2h)!=op.steps[commit].predecessors.end(),"GPU result transfer precedes host commit");
    auto no_return=order_request;no_return.links=std::span(mixed.links).first(1);expect(no_return,PlanStatus::no_legal_plan);
    // An explicitly sealed version is releasable only after every
    // consuming task and its commit. Reuse is NOT assumed by the planner.
    Fixture fanout(2);fanout.add(0,1024);fanout.add(1,1024);
    fanout.owned[3].accesses[0].data=fanout.data[2].version;
    fanout.owned[3].dependencies.push_back({1,DependencyKind::published});
    fanout.tasks[3].semantic.dependencies=fanout.owned[3].dependencies;
    auto fan_request=mixed.request(fanout.data,fanout.tasks);
    auto fan=generate_plan(fan_request);verify(fan_request,fan);
    for(auto& retire:fan.retirements)if(retire.version==fanout.data[2].version){
        for(Id id:{2,4})need(std::any_of(retire.after.begin(),retire.after.end(),[&](size_t i){return fan.steps[i].task==id&&fan.steps[i].kind==StepKind::commit;}),"fanout commit protection");
    }
    // A larger real-shaped frontier exercises calendar scaling without
    // implying independent content samples or physical GPU performance.
    Fixture large(48);for(size_t i=0;i<48;++i)large.add(i,i%3?1024:4096);
    World big;big.stores[0].bytes=big.stores[1].bytes=8*1024*1024;
    big.p.admitted[Resource::host_bytes]=big.p.admitted[Resource::device_bytes]=8*1024*1024;
    auto big_req=big.request(large.data,large.tasks);
    auto bt=std::chrono::steady_clock::now();auto big_plan=generate_plan(big_req);auto be=std::chrono::steady_clock::now();
    auto bc=verify(big_req,big_plan);need(bc.cpu+bc.gpu==96,"large frontier");
    // Real-shaped CPU frontier under the same fixed memory cap. Static
    // all-replica plan fails; proof-gated windows release sealed scores.
    World bounded;bounded.p.gpu_admitted=false;bounded.p.admitted[Resource::device_bytes]=0;
    bounded.p.admitted[Resource::host_bytes]=84*1024;bounded.stores[0].bytes=84*1024;
    auto er=bounded.request(fixture.data,fixture.tasks);
    expect(er,PlanStatus::no_legal_plan);
    er.limits.epoch_tasks=2;
    auto ep=generate_plan(er);auto ec=verify(er,ep);same(ep,generate_plan(er));
    need(ep.epochs.size()==12&&ec.cpu==24&&ec.commit==12&&ep.resident[Resource::host_bytes]<b.resident[Resource::host_bytes],"proof gated CPU windows");
    for(auto& d:fixture.data)d.sealed_ephemeral=false;
    expect(er,PlanStatus::no_legal_plan);
    for(size_t i=2;i<fixture.data.size();i+=4)fixture.data[i].sealed_ephemeral=true;
    // Same memory limit and semantic tasks, with windows too narrow to
    // keep producer and consumer together; cross-window versions survive.
    er.limits.epoch_tasks=1;auto split=generate_plan(er);verify(er,split);
    need(split.epochs.size()==24&&split.epochs.front().release.empty(),"producer survives to future consumer");
    auto cross=fan_request;cross.limits.epoch_tasks=2;
    auto cross_plan=generate_plan(cross);verify(cross,cross_plan);
    need(cross_plan.epochs.size()==2,"cross consumer epochs");
    for(auto key:cross_plan.epochs[0].release)need(key.first!=fanout.data[2].version,"fanout cannot retire early");
    need(std::any_of(cross_plan.epochs[1].release.begin(),cross_plan.epochs[1].release.end(),
        [&](auto key){return key.first==fanout.data[2].version;}),"last consumer retires");
    // Forced GPU score + host consume; reuse both copied inputs and
    // output replicas only after real epoch completion obligations.
    Fixture limited(12);for(size_t i=0;i<12;i++){
        limited.add(i,i%3?1024:4096);
        auto& variants=limited.owned[2*i].variants;variants.erase(variants.begin());
        limited.tasks[2*i].variants=variants;
        limited.data[4*i].sealed_ephemeral=limited.data[4*i+1].sealed_ephemeral=true;
    }
    World device_limit;device_limit.stores[1].bytes=18000;
    device_limit.p.admitted[Resource::device_bytes]=18000;
    auto dr=device_limit.request(limited.data,limited.tasks);
    expect(dr,PlanStatus::no_legal_plan);
    dr.limits.epoch_tasks=2;auto dp=generate_plan(dr);auto dc=verify(dr,dp);same(dp,generate_plan(dr));
    need(dp.epochs.size()==12&&dc.gpu==12&&dc.cpu==12&&dc.transfer==36&&dc.commit==12,"proof gated mixed windows");
    // Explicitly corrupt an epoch proof or reservation: the test-side
    // replay must reject it. No unsafe plan is handed to a runtime.
    auto rejects_plan=[&](ExecutionPlan bad){
        bool rejected=false;try{verify(dr,bad);}catch(const std::runtime_error&){rejected=true;}
        need(rejected,"invalid epoch plan rejected");
    };
    auto bad=dp;bad.epochs[0].release.clear();rejects_plan(bad);
    bad=dp;bad.steps[bad.epochs[1].first_step].predecessors.clear();rejects_plan(bad);
    bad=dp;--bad.epochs[0].resident[Resource::device_bytes];rejects_plan(bad);
    auto host=discover_host(1);
    std::cout<<"{\"actual_groups\":12,\"actual_candidates\":24,\"oracle_bytes\":"<<oracle.size()<<",\"sse_checksum\":"<<sse_checksum
      <<",\"semantic_tasks\":24,\"cpu_only_steps\":"<<b.steps.size()<<",\"mixed_steps\":"<<a.steps.size()
      <<",\"mixed_cpu\":"<<mc.cpu<<",\"mixed_gpu\":"<<mc.gpu<<",\"explicit_transfers\":"<<mc.transfer<<",\"transfer_bytes\":"<<mc.bytes
      <<",\"ordered_commits\":"<<mc.commit<<",\"cpu_modeled_ns\":"<<b.estimated_ns<<",\"mixed_modeled_ns\":"<<a.estimated_ns
      <<",\"mixed_attempts\":"<<a.attempts<<",\"planning_wall_ns\":"<<std::chrono::duration_cast<std::chrono::nanoseconds>(t1-t0).count()
      <<",\"retirements\":"<<a.retirements.size()<<",\"gpu_commit_transfer\":true,\"fanout_retirement\":true"
      <<",\"large_tasks\":96,\"large_steps\":"<<big_plan.steps.size()<<",\"large_attempts\":"<<big_plan.attempts
      <<",\"large_planning_wall_ns\":"<<std::chrono::duration_cast<std::chrono::nanoseconds>(be-bt).count()
      <<",\"cpu_epoch_count\":"<<ep.epochs.size()<<",\"cpu_epoch_cap_bytes\":"<<er.profile.admitted[Resource::host_bytes]
      <<",\"cpu_static_resident_bytes\":"<<b.resident[Resource::host_bytes]<<",\"cpu_epoch_peak_bytes\":"<<ep.resident[Resource::host_bytes]
      <<",\"mixed_epoch_count\":"<<dp.epochs.size()<<",\"mixed_epoch_device_cap_bytes\":"<<dr.profile.admitted[Resource::device_bytes]
      <<",\"mixed_epoch_device_peak_bytes\":"<<dp.resident[Resource::device_bytes]<<",\"mixed_epoch_transfers\":"<<dc.transfer
      <<",\"mixed_epoch_retirements\":"<<dp.retirements.size()<<",\"cross_epoch_fanout\":true,\"epoch_negative_checks\":true"
      <<",\"actual_host_affinity_lanes\":"<<host.lanes.size()<<",\"cost_kind\":\"conservative_model_not_measured\",\"deterministic\":true,\"replay_checks\":true,\"capacity_and_negative_checks\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

#include "hetero/planner.hpp"
#include <algorithm>
#include <limits>
#include <set>
#include <stdexcept>
#include <tuple>
namespace hetero {
namespace {
using U=uint64_t;
constexpr size_t none=SIZE_MAX;
struct Invalid:std::runtime_error{using runtime_error::runtime_error;};
struct Infeasible:std::runtime_error{using runtime_error::runtime_error;};
struct Exhausted:std::runtime_error{using runtime_error::runtime_error;};
void check(bool b,const char* m){if(!b)throw Invalid(m);}
void feasible(bool b,const char* m){if(!b)throw Infeasible(m);}
U add(U a,U b){feasible(b<=UINT64_MAX-a,"time/resource overflow");return a+b;}
U mul(U a,U b){feasible(!b||a<=UINT64_MAX/b,"transfer overflow");return a*b;}
bool known(Cost c){return c.ns&&c.kind!=CostKind::unknown;}
bool known_kind(CostKind k){return k==CostKind::measured||k==CostKind::conservative;}
bool version_valid(DataVersion v){return v.session&&v.object&&v.version;}
void dedup(std::vector<size_t>& x){std::sort(x.begin(),x.end());x.erase(std::unique(x.begin(),x.end()),x.end());}
struct Replica {size_t step=none;};
template<class T>struct Point {U time;T used;};
template<class T>using Timeline=std::vector<Point<T>>;
template<class T>size_t at(const Timeline<T>& x,U time){
    auto it=std::upper_bound(x.begin(),x.end(),time,[](U t,const auto& p){return t<p.time;});
    return size_t(std::prev(it)-x.begin());
}
template<class T>size_t split(Timeline<T>& x,U time){
    auto i=at(x,time);if(x[i].time==time)return i;
    auto usage=x[i].used;x.insert(x.begin()+i+1,{time,usage});return i+1;
}
struct Calendar {
    // Flat cumulative timelines: copies are contiguous instead of
    // allocating a tree node and a per-device tree at every change.
    Timeline<Credits> global{{0,{}}};
    std::map<Id,Timeline<U>> devices;
    Credits peak{};
    void insert(U start,U end,const Credits& c,Id device,U lanes){
        auto a=split(global,start),b=split(global,end);
        for(;a<b;++a)for(size_t k=0;k<c.v.size();++k){
            auto& u=global[a].used.v[k];u=add(u,c.v[k]);peak.v[k]=std::max(peak.v[k],u);
        }
        auto [it,added]=devices.try_emplace(device,Timeline<U>{{0,0}});
        (void)added;auto& x=it->second;
        a=split(x,start);b=split(x,end);
        for(;a<b;++a)x[a].used=add(x[a].used,lanes);
    }
};
struct State {
    std::vector<PlanStep> steps;
    std::map<std::pair<DataVersion,Id>,Replica> replicas;
    std::map<Id,U> storage_used;
    Credits resident{};
    Calendar calendar;
};
struct Done {size_t computed,published,committed;};
struct Context {
    const PlanRequest& r;
    std::map<Id,const PlanDevice*> dev;
    std::map<Id,const PlanStorage*> store;
    std::map<DataVersion,const PlanData*> data;
    std::map<Id,const PlanTask*> task;
    std::map<DataVersion,Id> writers;
    std::map<Id,std::set<Id>> parents;
    std::map<Id,Id> prev_commit;
    size_t attempts{};
    size_t epoch_first{};
    U epoch_floor{};
    std::vector<size_t> epoch_barrier;
    explicit Context(const PlanRequest& q):r(q){}
    void count(){if(attempts>=r.limits.attempts)throw Exhausted("candidate budget");++attempts;}
    bool allowed(const PlanDevice& d)const{
        return d.kind==DeviceKind::cpu||(r.profile.gpu_admitted&&(d.kind==DeviceKind::cuda||d.kind==DeviceKind::dma));
    }
    bool fits(const State& s,const Credits& usage,const Credits& extra,Id device,U used_lanes)const{
        for(size_t k=0;k<extra.v.size();++k){
            U cap=r.profile.admitted.v[k];
            if(s.resident.v[k]>cap||usage.v[k]>cap-s.resident.v[k]||
               extra.v[k]>cap-s.resident.v[k]-usage.v[k])return false;
        }
        auto& d=*dev.at(device);
        U lanes=d.kind==DeviceKind::cpu?extra[Resource::cpu_lanes]:1;
        return lanes&&used_lanes<=d.lanes&&lanes<=d.lanes-used_lanes;
    }
    U earliest(const State& s,const Credits& c,Id device,U ready,U duration)const{
        feasible(fits(s,Credits{},c,device,0),"step cannot fit empty calendar");
        const auto& global=s.calendar.global;
        const auto local=s.calendar.devices.find(device);
        const Timeline<U>* lanes=local==s.calendar.devices.end()?nullptr:&local->second;
        size_t gi=at(global,ready),li=lanes?at(*lanes,ready):0;
        U start=ready;
        // Walk union of global and device capacity change points once.
        for(;;){
            const bool more_g=gi+1<global.size(),more_l=lanes&&li+1<lanes->size();
            const bool more=more_g||more_l;
            U g=more_g?global[gi+1].time:UINT64_MAX;
            U l=more_l?(*lanes)[li+1].time:UINT64_MAX;
            U next=std::min(g,l);
            if(!fits(s,global[gi].used,c,device,lanes?(*lanes)[li].used:0)){
                feasible(more,"no capacity interval");start=next;
            }else if(!more||(next>=start&&duration<=next-start))return start;
            feasible(more,"no capacity interval");
            if(more_g&&g==next)++gi;
            if(more_l&&l==next)++li;
        }
    }
    void resident_add(State& s,DataVersion v,Id where){
        const auto& b=*data.at(v);const auto& m=*store.at(where);
        if(s.replicas.contains({v,where}))return;
        U current=s.storage_used[where];feasible(current<=m.bytes&&b.bytes<=m.bytes-current,"storage capacity");
        auto res=m.location==Location::device?Resource::device_bytes:Resource::host_bytes;
        s.resident[res]=add(s.resident[res],b.bytes);
        if(m.location==Location::pinned)s.resident[Resource::pinned_bytes]=add(s.resident[Resource::pinned_bytes],b.bytes);
        s.storage_used[where]=current+b.bytes;
        // Static reservation covers the whole plan, including prior steps.
        for(size_t k=0;k<s.resident.v.size();++k){
            auto cap=r.profile.admitted.v[k];
            feasible(s.resident.v[k]<=cap&&s.calendar.peak.v[k]<=cap-s.resident.v[k],
                     "resident plus transient budget");
        }
    }
    size_t append(State& s,PlanStep p,U duration){
        if(s.steps.size()>=r.limits.steps)throw Exhausted("step budget");
        feasible(duration&&p.charge.valid()&&allowed(*dev.at(p.device)),"invalid step capacity");
        p.predecessors.insert(p.predecessors.end(),epoch_barrier.begin(),epoch_barrier.end());
        dedup(p.predecessors);U t=epoch_floor;
        for(auto i:p.predecessors){check(i<s.steps.size(),"step predecessor");t=std::max(t,s.steps[i].end_ns);}
        auto start=earliest(s,p.charge,p.device,t,duration);
        auto end=add(start,duration);
        auto lanes=dev.at(p.device)->kind==DeviceKind::cpu?p.charge[Resource::cpu_lanes]:1;
        s.calendar.insert(start,end,p.charge,p.device,lanes);
        p.start_ns=start;p.end_ns=end;s.steps.push_back(std::move(p));return s.steps.size()-1;
    }
    size_t ensure(State& s,DataVersion version,Id destination,Id task_id){
        auto it=s.replicas.find({version,destination});if(it!=s.replicas.end())return it->second.step;
        std::vector<const PlanLink*> routes;
        for(const auto& link:r.links)
            if(link.to==destination&&known_kind(link.cost_kind)&&allowed(*dev.at(link.engine))&&
               (!link.exact_bytes||link.exact_bytes==data.at(version)->bytes)&&
               s.replicas.contains({version,link.from}))routes.push_back(&link);
        feasible(!routes.empty(),"no legal direct data transfer");
        auto apply=[&](State& candidate,const PlanLink& link){
            count();
            auto source=candidate.replicas.at({version,link.from});
            resident_add(candidate,version,destination);
            U n=data.at(version)->bytes;
            U duration=link.exact_bytes?link.exact_ns:add(link.latency_ns,mul(n/link.bytes_per_us+(n%link.bytes_per_us!=0),1000));
            Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;
            PlanStep step{StepKind::transfer,task_id,link.engine,0,0,0,c,{},version,link.from,destination,n};
            if(source.step!=none)step.predecessors.push_back(source.step);
            auto i=append(candidate,std::move(step),duration);
            candidate.replicas.emplace(std::make_pair(version,destination),Replica{i});
            return i;
        };
        if(routes.size()==1)return apply(s,*routes.front());
        std::optional<State> best;size_t best_step=none;U best_end=UINT64_MAX,best_from=UINT64_MAX,best_engine=UINT64_MAX;
        for(const auto* route:routes){
            const auto& link=*route;
            try{
                State candidate=s;auto i=apply(candidate,link);
                auto end=candidate.steps[i].end_ns;
                if(std::tie(end,link.from,link.engine)<std::tie(best_end,best_from,best_engine)){
                    best=std::move(candidate);best_step=i;best_end=end;best_from=link.from;best_engine=link.engine;
                }
            }catch(const Infeasible&){}
        }
        feasible(best.has_value(),"no legal direct data transfer");
        s=std::move(*best);return best_step;
    }
    void validate(State& s){
        check(r.profile.snapshot&&r.profile.admitted.valid()&&r.limits.tasks&&r.limits.variants_per_task&&r.limits.steps&&r.limits.attempts&&r.limits.descriptors,"invalid profile/budget");
        switch(r.limits.placement){
            case PlacementPolicy::earliest_finish:case PlacementPolicy::prefer_cuda:
            case PlacementPolicy::prefer_cpu:case PlacementPolicy::minimize_transfer:break;
            default:throw Invalid("placement policy");
        }
        if(r.tasks.size()>r.limits.tasks)throw Exhausted("task budget");
        check(!r.tasks.empty()&&!r.devices.empty()&&!r.storage.empty(),"empty graph");
        size_t remaining=r.limits.descriptors;
        auto account=[&](size_t n){if(n>remaining)throw Exhausted("descriptor budget");remaining-=n;};
        account(r.devices.size());account(r.storage.size());account(r.data.size());account(r.links.size());
        for(const auto& t:r.tasks){account(t.semantic.dependencies.size());account(t.semantic.accesses.size());account(t.variants.size());}
        for(const auto& b:r.data)account(b.initial_locations.size());
        for(const auto& m:r.storage)check(m.id&&m.bytes&&(m.location==Location::host||m.location==Location::pinned||m.location==Location::device)&&store.emplace(m.id,&m).second,"storage identity");
        for(const auto& d:r.devices){
            check(d.id&&d.lanes&&store.contains(d.storage)&&dev.emplace(d.id,&d).second,"device identity");
            if(d.kind==DeviceKind::cpu)check(store.at(d.storage)->location!=Location::device&&d.lanes<=r.profile.admitted[Resource::cpu_lanes],"CPU lanes/location");
            if(d.kind==DeviceKind::cuda)check(store.at(d.storage)->location==Location::device,"GPU location");
        }
        if(r.commit_device)check(dev.contains(r.commit_device)&&dev.at(r.commit_device)->kind==DeviceKind::cpu,"commit device");
        std::set<std::tuple<Id,Id,Id,U>> routes;
        std::map<std::tuple<Id,Id,Id>,bool> exact_mode;
        for(const auto& l:r.links){
            const bool exact=l.exact_bytes!=0;
            check(l.from!=l.to&&store.contains(l.from)&&store.contains(l.to)&&dev.contains(l.engine)&&dev.at(l.engine)->kind==DeviceKind::dma&&
                (exact?l.exact_ns&&!l.bytes_per_us&&!l.latency_ns:l.bytes_per_us&&!l.exact_ns)&&
                routes.emplace(l.from,l.to,l.engine,l.exact_bytes).second,"transfer route");
            auto [it,inserted]=exact_mode.emplace(std::make_tuple(l.from,l.to,l.engine),exact);
            check(inserted||it->second==exact,"mixed exact and legacy transfer pricing");
        }
        for(const auto& b:r.data){
            check(version_valid(b.version)&&b.bytes&&data.emplace(b.version,&b).second,"data identity");
            std::set<Id> seen;
            for(auto loc:b.initial_locations){
                check(store.contains(loc)&&seen.insert(loc).second,"initial replica identity");
                feasible(store.at(loc)->location!=Location::device||r.profile.gpu_admitted,"device replica without authority");
                resident_add(s,b.version,loc);s.replicas.emplace(std::make_pair(b.version,loc),Replica{});
            }
        }
        std::map<Id,std::map<U,Id>> domains;
        for(const auto& t:r.tasks){
            const auto& q=t.semantic;
            check(valid_task(q)&&t.equivalence&&!t.variants.empty()&&task.emplace(q.task,&t).second,"invalid semantic task");
            if(t.variants.size()>r.limits.variants_per_task)throw Exhausted("variant budget");
            std::set<std::pair<Id,Id>> impls;
            for(const auto& v:t.variants)check(dev.contains(v.capability.device)&&v.capability.kind==dev.at(v.capability.device)->kind&&impls.emplace(v.capability.device,v.capability.implementation).second,"variant device/identity");
            if(q.commit_domain)check(r.commit_device&&known(t.commit_cost)&&known_kind(t.commit_cost.kind)&&domains[q.commit_domain].emplace(q.sequence,q.task).second,"commit domain");
            for(const auto& a:q.accesses){
                check(data.contains(a.data)&&a.offset<=data.at(a.data)->bytes&&a.bytes<=data.at(a.data)->bytes-a.offset,"data range");
                if(a.write)check(a.offset==0&&a.bytes==data.at(a.data)->bytes&&data.at(a.data)->initial_locations.empty()&&writers.emplace(a.data,q.task).second,"single immutable whole-version writer");
            }
        }
        for(const auto& [domain,seq]:domains){
            (void)domain;Id prior=0;
            for(auto [n,id]:seq){(void)n;if(prior){parents[id].insert(prior);prev_commit[id]=prior;}prior=id;}
        }
        for(const auto& [id,t]:task){
            for(auto dep:t->semantic.dependencies){check(task.contains(dep.task),"unknown predecessor");parents[id].insert(dep.task);}
            for(auto a:t->semantic.accesses)if(!a.write){
                if(writers.contains(a.data)){
                    auto writer=writers.at(a.data);check(writer!=id,"read own unpublished output");parents[id].insert(writer);
                }else check(!data.at(a.data)->initial_locations.empty(),"missing source version");
            }
        }
    }
    ExecutionPlan run(){
        State s;validate(s);std::map<Id,Done> done;
        std::map<DataVersion,size_t> remaining;
        std::map<Id,std::set<DataVersion>> task_versions;
        for(const auto& [id,t]:task){
            auto& versions=task_versions[id];
            for(auto a:t->semantic.accesses)versions.insert(a.data);
            for(auto v:versions)++remaining[v];
        }
        std::map<std::pair<DataVersion,Id>,Replica> retired;
        std::vector<PlanEpoch> epochs;
        Credits peak_resident{};
        size_t epoch_count=0;
        auto close_epoch=[&]{
            PlanEpoch e{epoch_first,s.steps.size(),s.resident,{}};
            for(size_t k=0;k<peak_resident.v.size();++k)
                peak_resident.v[k]=std::max(peak_resident.v[k],s.resident.v[k]);
            // No retirement inferred from estimated times. The complete
            // prior epoch is the actual proof barrier; all future steps
            // explicitly depend on its terminal steps.
            for(auto it=s.replicas.begin();it!=s.replicas.end();){
                auto [v,loc]=it->first;
                if(!data.at(v)->sealed_ephemeral||remaining[v]){++it;continue;}
                e.release.push_back(it->first);
                check(retired.emplace(it->first,it->second).second,"duplicate retirement");
                auto bytes=data.at(v)->bytes;
                auto kind=store.at(loc)->location;
                s.storage_used[loc]-=bytes;
                s.resident[kind==Location::device?Resource::device_bytes:Resource::host_bytes]-=bytes;
                if(kind==Location::pinned)s.resident[Resource::pinned_bytes]-=bytes;
                it=s.replicas.erase(it);
            }
            std::set<size_t> terminal;
            for(size_t i=epoch_first;i<s.steps.size();++i){
                terminal.insert(i);
                for(auto pred:s.steps[i].predecessors)if(pred>=epoch_first)terminal.erase(pred);
                epoch_floor=std::max(epoch_floor,s.steps[i].end_ns);
            }
            epoch_barrier.assign(terminal.begin(),terminal.end());
            epochs.push_back(std::move(e));
            epoch_first=s.steps.size();epoch_count=0;s.calendar=Calendar{};
        };
        while(done.size()<task.size()){
            Id id=0;
            for(const auto& [k,t]:task){(void)t;if(!done.contains(k)&&std::all_of(parents[k].begin(),parents[k].end(),[&](Id p){return done.contains(p);})){id=k;break;}}
            check(id,"cyclic semantic/commit graph");const auto& t=*task.at(id);const auto& q=t.semantic;
            std::optional<State> best;Done best_done{};
            using Rank=std::tuple<U,U,U,U,Id,Id>;
            Rank best_rank{UINT64_MAX,UINT64_MAX,UINT64_MAX,UINT64_MAX,UINT64_MAX,UINT64_MAX};
            const size_t prior_steps=s.steps.size();
            for(const auto& v:t.variants){
                count();const auto& c=v.capability;const auto& d=*dev.at(c.device);
                if(c.equivalence!=t.equivalence||!known(v.cost)||!known_kind(v.cost.kind)||!allowed(d)||!eligible(q,c,r.profile.admitted))continue;
                if(d.kind!=DeviceKind::cpu&&d.kind!=DeviceKind::cuda)continue;
                if(!c.resources[Resource::task_slots]||!c.resources[Resource::event_slots]||(d.kind==DeviceKind::cpu&&!c.resources[Resource::cpu_lanes]))continue;
                try{
                    State trial=t.variants.size()==1?std::move(s):s;std::vector<size_t> deps;
                    for(auto dep:q.dependencies){
                        const auto& x=done.at(dep.task);
                        switch(dep.kind){
                            case DependencyKind::computed:deps.push_back(x.computed);break;
                            case DependencyKind::published:deps.push_back(x.published);break;
                            case DependencyKind::committed:deps.push_back(x.committed);break;
                            default:throw Invalid("dependency kind");
                        }
                    }
                    for(auto a:q.accesses)if(!a.write){auto step=ensure(trial,a.data,d.storage,id);if(step!=none)deps.push_back(step);}
                    for(auto a:q.accesses)if(a.write)resident_add(trial,a.data,d.storage);
                    PlanStep step{StepKind::compute,id,d.id,c.implementation,0,0,c.resources,std::move(deps)};
                    auto compute=append(trial,std::move(step),v.cost.ns);
                    for(auto a:q.accesses)if(a.write)trial.replicas.emplace(std::make_pair(a.data,d.storage),Replica{compute});
                    size_t commit=compute;
                    if(q.commit_domain){
                        // This initial contract models provider completion as
                        // numeric publication. Normative commit is distinct.
                        Credits cost{};cost[Resource::cpu_lanes]=cost[Resource::task_slots]=cost[Resource::event_slots]=1;
                        PlanStep ordered{StepKind::commit,id,r.commit_device,0,0,0,cost,{compute}};
                        // Normative commit runs on host and may inspect
                        // the task's declared inputs and outputs. Do not
                        // pretend GPU-produced bytes are host-visible.
                        for(auto a:q.accesses){
                            auto step=ensure(trial,a.data,dev.at(r.commit_device)->storage,id);
                            if(step!=none)ordered.predecessors.push_back(step);
                        }
                        if(prev_commit.contains(id))ordered.predecessors.push_back(done.at(prev_commit.at(id)).committed);
                        commit=append(trial,std::move(ordered),t.commit_cost.ns);
                    }
                    U end=trial.steps[commit].end_ns,ce=trial.steps[compute].end_ns;
                    U miss=0,copy_bytes=0;
                    if(r.limits.placement!=PlacementPolicy::earliest_finish){
                        if(r.limits.placement==PlacementPolicy::prefer_cuda)miss=d.kind!=DeviceKind::cuda;
                        if(r.limits.placement==PlacementPolicy::prefer_cpu)miss=d.kind!=DeviceKind::cpu;
                        for(size_t k=prior_steps;k<trial.steps.size();++k)
                            if(trial.steps[k].kind==StepKind::transfer)copy_bytes=add(copy_bytes,trial.steps[k].bytes);
                    }
                    const Rank rank{miss,copy_bytes,end,ce,c.implementation,d.id};
                    if(!best||rank<best_rank){
                        best=std::move(trial);best_done={compute,compute,commit};best_rank=rank;
                    }
                }catch(const Infeasible&){if(t.variants.size()==1)throw;}
            }
            feasible(best.has_value(),"no legal equivalent placement");
            s=std::move(*best);done.emplace(id,best_done);
            for(auto v:task_versions[id])--remaining[v];
            ++epoch_count;
            if(r.limits.epoch_tasks&&epoch_count>=r.limits.epoch_tasks)close_epoch();
        }
        if(epoch_count)close_epoch();
        U end=0;for(const auto& x:s.steps)end=std::max(end,x.end_ns);
        std::map<std::pair<DataVersion,Id>,std::vector<size_t>> uses;
        for(size_t i=0;i<s.steps.size();++i){
            const auto& x=s.steps[i];
            if(x.kind==StepKind::transfer){
                uses[{x.version,x.from}].push_back(i);
                uses[{x.version,x.to}].push_back(i);
            }else{
                for(auto a:task.at(x.task)->semantic.accesses)
                    uses[{a.data,dev.at(x.device)->storage}].push_back(i);
            }
        }
        std::map<DataVersion,std::vector<size_t>> commits_by_version;
        for(const auto& [id,t]:task)for(auto a:t->semantic.accesses)
            if(data.at(a.data)->sealed_ephemeral)commits_by_version[a.data].push_back(done.at(id).committed);
        std::vector<ReplicaRetirement> retirements;
        retired.insert(s.replicas.begin(),s.replicas.end());
        for(const auto& [key,replica]:retired){
            const auto& [v,loc]=key;
            if(!data.at(v)->sealed_ephemeral)continue;
            auto after=uses[key];
            if(replica.step!=none)after.push_back(replica.step);
            // Conservatively include semantic commit for every consumer
            // or producer of the version, even on another storage.
            const auto& commits=commits_by_version[v];
            after.insert(after.end(),commits.begin(),commits.end());
            dedup(after);retirements.push_back({v,loc,std::move(after)});
        }
        return {PlanStatus::ok,"",std::move(s.steps),end,peak_resident,attempts,std::move(retirements),std::move(epochs)};
    }
};
}
ExecutionPlan generate_plan(const PlanRequest& r){
    Context c(r);try{return c.run();}
    catch(const Invalid& e){return {PlanStatus::invalid,e.what(),{},0,{},c.attempts,{},{}};}
    catch(const Infeasible& e){return {PlanStatus::no_legal_plan,e.what(),{},0,{},c.attempts,{},{}};}
    catch(const Exhausted& e){return {PlanStatus::budget_exhausted,e.what(),{},0,{},c.attempts,{},{}};}
}
}

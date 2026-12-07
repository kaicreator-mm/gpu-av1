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
struct Usage {Credits credits{};std::map<Id,U> lanes;};
struct Calendar {
    // Piecewise constant active usage, half-open intervals. Maintain
    // actual cumulative usage at change points, not signed byte deltas.
    std::map<U,Usage> points{{0,{}}};
    Credits peak{};
    std::map<U,Usage>::iterator split(U time){
        auto it=points.lower_bound(time);
        if(it!=points.end()&&it->first==time)return it;
        return points.emplace_hint(it,time,std::prev(it)->second);
    }
    void insert(U start,U end,const Credits& c,Id device,U lanes){
        auto a=split(start),b=split(end);
        for(;a!=b;++a){
            auto& u=a->second;
            for(size_t k=0;k<c.v.size();++k){
                u.credits.v[k]=add(u.credits.v[k],c.v[k]);
                peak.v[k]=std::max(peak.v[k],u.credits.v[k]);
            }
            u.lanes[device]=add(u.lanes[device],lanes);
        }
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
    explicit Context(const PlanRequest& q):r(q){}
    void count(){if(attempts>=r.limits.attempts)throw Exhausted("candidate budget");++attempts;}
    bool allowed(const PlanDevice& d)const{
        return d.kind==DeviceKind::cpu||(r.profile.gpu_admitted&&(d.kind==DeviceKind::cuda||d.kind==DeviceKind::dma));
    }
    bool fits(const State& s,const Usage& usage,const Credits& extra,Id device)const{
        for(size_t k=0;k<extra.v.size();++k){
            U cap=r.profile.admitted.v[k];
            if(s.resident.v[k]>cap||usage.credits.v[k]>cap-s.resident.v[k]||
               extra.v[k]>cap-s.resident.v[k]-usage.credits.v[k])return false;
        }
        if(device){
            auto& d=*dev.at(device);
            U lanes=d.kind==DeviceKind::cpu?extra[Resource::cpu_lanes]:1;
            auto it=usage.lanes.find(device);
            U used=it==usage.lanes.end()?0:it->second;
            if(!lanes||used>d.lanes||lanes>d.lanes-used)return false;
        }
        return true;
    }
    U earliest(const State& s,const Credits& c,Id device,U ready,U duration)const{
        feasible(fits(s,Usage{},c,device),"step cannot fit empty calendar");
        auto it=std::prev(s.calendar.points.upper_bound(ready));
        U start=ready;
        // A contiguous feasible run must cover the complete duration.
        // Skip each blocked interval once instead of repeatedly scanning
        // every prior task at every potential start.
        for(;;){
            auto next=std::next(it);
            if(!fits(s,it->second,c,device)){
                feasible(next!=s.calendar.points.end(),"no capacity interval");
                start=next->first;
            }else if(next==s.calendar.points.end()||
                     (next->first>=start&&duration<=next->first-start)){
                return start;
            }
            feasible(next!=s.calendar.points.end(),"no capacity interval");
            it=next;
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
        dedup(p.predecessors);U t=0;
        for(auto i:p.predecessors){check(i<s.steps.size(),"step predecessor");t=std::max(t,s.steps[i].end_ns);}
        auto start=earliest(s,p.charge,p.device,t,duration);
        auto end=add(start,duration);
        auto lanes=dev.at(p.device)->kind==DeviceKind::cpu?p.charge[Resource::cpu_lanes]:1;
        s.calendar.insert(start,end,p.charge,p.device,lanes);
        p.start_ns=start;p.end_ns=end;s.steps.push_back(std::move(p));return s.steps.size()-1;
    }
    size_t ensure(State& s,DataVersion version,Id destination,Id task_id){
        auto it=s.replicas.find({version,destination});if(it!=s.replicas.end())return it->second.step;
        std::optional<State> best;size_t best_step=none;U best_end=UINT64_MAX;Id best_from=UINT64_MAX,best_engine=UINT64_MAX;
        // Direct route only for initial frontier. Unknown costs and
        // unauthorized engines cannot be selected.
        for(const auto& link:r.links){
            if(link.to!=destination||!known_kind(link.cost_kind)||!allowed(*dev.at(link.engine)))continue;
            auto source=s.replicas.find({version,link.from});if(source==s.replicas.end())continue;
            count();
            try{
                State candidate=s;resident_add(candidate,version,destination);
                U n=data.at(version)->bytes;
                U duration=add(link.latency_ns,mul(n/link.bytes_per_us+(n%link.bytes_per_us!=0),1000));
                Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;
                PlanStep step{StepKind::transfer,task_id,link.engine,0,0,0,c,{},version,link.from,destination,n};
                if(source->second.step!=none)step.predecessors.push_back(source->second.step);
                auto i=append(candidate,std::move(step),duration);candidate.replicas.emplace(std::make_pair(version,destination),Replica{i});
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
        std::set<std::tuple<Id,Id,Id>> routes;
        for(const auto& l:r.links)check(l.from!=l.to&&store.contains(l.from)&&store.contains(l.to)&&dev.contains(l.engine)&&dev.at(l.engine)->kind==DeviceKind::dma&&l.bytes_per_us&&routes.emplace(l.from,l.to,l.engine).second,"transfer route");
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
        while(done.size()<task.size()){
            Id id=0;
            for(const auto& [k,t]:task){(void)t;if(!done.contains(k)&&std::all_of(parents[k].begin(),parents[k].end(),[&](Id p){return done.contains(p);})){id=k;break;}}
            check(id,"cyclic semantic/commit graph");const auto& t=*task.at(id);const auto& q=t.semantic;
            std::optional<State> best;Done best_done{};U best_end=UINT64_MAX,best_compute=UINT64_MAX;Id best_impl=UINT64_MAX,best_device=UINT64_MAX;
            for(const auto& v:t.variants){
                count();const auto& c=v.capability;const auto& d=*dev.at(c.device);
                if(c.equivalence!=t.equivalence||!known(v.cost)||!known_kind(v.cost.kind)||!allowed(d)||!eligible(q,c,r.profile.admitted))continue;
                if(d.kind!=DeviceKind::cpu&&d.kind!=DeviceKind::cuda)continue;
                if(!c.resources[Resource::task_slots]||!c.resources[Resource::event_slots]||(d.kind==DeviceKind::cpu&&!c.resources[Resource::cpu_lanes]))continue;
                try{
                    State trial=s;std::vector<size_t> deps;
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
                    if(std::tie(end,ce,c.implementation,d.id)<std::tie(best_end,best_compute,best_impl,best_device)){
                        best=std::move(trial);best_done={compute,compute,commit};best_end=end;best_compute=ce;best_impl=c.implementation;best_device=d.id;
                    }
                }catch(const Infeasible&){}
            }
            feasible(best.has_value(),"no legal equivalent placement");
            s=std::move(*best);done.emplace(id,best_done);
        }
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
        std::vector<ReplicaRetirement> retirements;
        for(const auto& [key,replica]:s.replicas){
            const auto& [v,loc]=key;
            if(!data.at(v)->sealed_ephemeral)continue;
            auto after=uses[key];
            if(replica.step!=none)after.push_back(replica.step);
            // Conservatively include semantic commit for every consumer
            // or producer of the version, even on another storage.
            for(const auto& [id,t]:task)
                if(std::any_of(t->semantic.accesses.begin(),t->semantic.accesses.end(),
                    [&](const DataAccess& a){return a.data==v;}))
                    after.push_back(done.at(id).committed);
            dedup(after);retirements.push_back({v,loc,std::move(after)});
        }
        return {PlanStatus::ok,"",std::move(s.steps),end,s.resident,attempts,std::move(retirements)};
    }
};
}
ExecutionPlan generate_plan(const PlanRequest& r){
    Context c(r);try{return c.run();}
    catch(const Invalid& e){return {PlanStatus::invalid,e.what(),{},0,{},c.attempts,{}};}
    catch(const Infeasible& e){return {PlanStatus::no_legal_plan,e.what(),{},0,{},c.attempts,{}};}
    catch(const Exhausted& e){return {PlanStatus::budget_exhausted,e.what(),{},0,{},c.attempts,{}};}
}
}

#include "hetero/device_plan.hpp"
#include <algorithm>
#include <exception>
#include <chrono>
#include <set>
#include <stdexcept>
#include <thread>
namespace hetero {
namespace {
using Clock=std::chrono::steady_clock;
uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
struct Replica {
    std::unique_ptr<VersionLifetime> life;
    bool initial{},retired{};
    size_t remaining{};
    std::optional<size_t> birth;
};
struct Alternative {PlanStep step;DeviceWork work;std::vector<ReplicaKey> reads;};
struct Node{
    Operation op,release_op;
    DeviceWork work;
    std::unique_ptr<VersionLifetime> held;
    bool releasing{};
    std::optional<Ticket> ticket;
    std::unique_ptr<CompletionEvent> event;
    std::vector<ReplicaKey> reads,writes;
    bool done{};
    Clock::time_point admitted_at{};
    Id route_cost_version{};
    std::vector<Alternative> alternatives{};
};
}
static DevicePlanStats execute_device_plan_impl(PlanRequest r,uint64_t control,DevicePlanBackend& backend,bool serialized,DeviceDispatch dispatch,bool trace,DeviceExecution execution,DeviceObserver observe,DeviceRouteSelector select,const ExecutionPlan* expected,const DeviceReadyPriority* priority=nullptr){
    auto started=Clock::now();DevicePlanStats stats;
    auto& caps=r.profile.admitted;
    need(control<caps[Resource::host_bytes]&&caps[Resource::pinned_bytes]<=caps[Resource::host_bytes]-control,"precharged frontier");
    caps[Resource::host_bytes]-=control;
    auto plan=generate_plan(r);stats.planning_ns=ns(started);
    need(plan.status==PlanStatus::ok&&!plan.epochs.empty()&&!plan.steps.empty(),"no legal device plan");
    if(expected){
        need(expected->status==plan.status&&expected->reason==plan.reason&&
            expected->estimated_ns==plan.estimated_ns&&expected->resident==plan.resident&&
            expected->attempts==plan.attempts&&expected->epochs==plan.epochs&&
            expected->retirements==plan.retirements&&expected->steps.size()==plan.steps.size(),
            "generated plan mismatch");
        for(size_t i=0;i<plan.steps.size();++i){
            const auto& a=plan.steps[i];const auto& b=expected->steps[i];
            need(a.kind==b.kind&&a.task==b.task&&a.device==b.device&&a.implementation==b.implementation&&
                a.start_ns==b.start_ns&&a.end_ns==b.end_ns&&a.charge==b.charge&&
                a.predecessors==b.predecessors&&a.version==b.version&&a.from==b.from&&a.to==b.to&&
                a.bytes==b.bytes,"generated step mismatch");
        }
    }
    // Independently bind priorities to the exact regenerated plan before
    // any backend operation. Never accept a caller-invented rank.
    std::vector<uint64_t> rank;
    std::vector<size_t> priority_order;
    if(priority){
        need(expected&&!serialized&&!select&&dispatch==DeviceDispatch::queues&&execution==DeviceExecution::rolling,
            "priority requires checked rolling queues");
        const auto count=plan.steps.size();
        need(control>=device_priority_control_bytes&&count<=device_priority_max_steps&&
            priority->prefix>0&&priority->prefix<=device_priority_max_steps&&priority->remaining_ns.size()==count,
            "priority bounds or control");
        rank.resize(count);
        for(size_t i=count;i-->0;){
            const auto& step=plan.steps[i];
            need(step.end_ns>step.start_ns,"priority step duration");
            const auto duration=step.end_ns-step.start_ns;
            need(rank[i]<=UINT64_MAX-duration,"priority overflow");
            rank[i]+=duration;
            for(auto p:step.predecessors){
                need(p<i,"priority predecessor");
                rank[p]=std::max(rank[p],rank[i]);
            }
        }
        need(std::equal(rank.begin(),rank.end(),priority->remaining_ns.begin()),"priority plan rank mismatch");
        priority_order.reserve(count);
    }
    std::map<Id,const PlanDevice*> devices;
    std::map<Id,Location> storage;
    std::map<Id,const PlanTask*> tasks;
    std::map<ReplicaKey,Replica> replicas;
    for(auto& d:r.devices)devices.emplace(d.id,&d);
    for(auto& s:r.storage)storage.emplace(s.id,s.location);
    for(auto& t:r.tasks)tasks.emplace(t.semantic.task,&t);
    for(auto& d:r.data){
        need(d.sealed_ephemeral,"unsealed version unsupported");
        for(auto l:d.initial_locations)replicas[{d.version,l}].initial=true;
    }
    // The backend cannot change or substitute a route. Match actual
    // charged storage to the generated plan before provider submission.
    CreditLedger ledger([&]{
        for(size_t k=0;k<caps.v.size();k++){
            need(plan.resident.v[k]<=caps.v[k],"resident budget");
            caps.v[k]-=plan.resident.v[k];
        }
        return caps;
    }());
    stats.resident=plan.resident;stats.estimated_ns=plan.estimated_ns;
    if(trace)stats.trace.resize(plan.steps.size());
    std::map<DataVersion,Id> held_ids;
    const bool pre_resident=select&&plan.epochs.size()==1&&r.links.empty()&&
        std::all_of(r.tasks.begin(),r.tasks.end(),[](const PlanTask& t){
            return !t.semantic.commit_domain&&std::none_of(t.semantic.accesses.begin(),t.semantic.accesses.end(),[](auto a){return a.write;});
        })&&std::all_of(r.data.begin(),r.data.end(),[](const PlanData& d){return !d.initial_locations.empty();});
    auto validate_work=[&](const PlanStep& s,const DeviceWork& w){
        need(w.work.valid()&&w.kept.valid()&&w.release.valid()&&w.work[Resource::task_slots]&&w.work[Resource::event_slots],"route credits");
        for(size_t k=0;k<caps.v.size();++k)need(w.kept.v[k]<=w.work.v[k]&&w.release.v[k]<=UINT64_MAX-w.kept.v[k]&&
                std::max(w.work.v[k],w.kept.v[k]+w.release.v[k])==s.charge.v[k]&&s.charge.v[k]<=caps.v[k],"route charge mismatch");
        if(w.retained){
            need(s.kind==StepKind::compute&&w.retained->session&&w.retained->object&&w.retained->version&&w.release[Resource::task_slots]&&w.release[Resource::event_slots],"retained identity");
            auto [it,ok]=held_ids.emplace(*w.retained,s.task);need(ok||it->second==s.task,"retained version collision");
            for(auto& d:r.data)need(d.version!=*w.retained,"retained version aliases graph");
        }else need(w.kept==Credits{}&&w.release==Credits{},"ordinary route retention");
    };
    std::vector<Node> nodes;nodes.reserve(plan.steps.size());
    std::vector<size_t> degree(plan.steps.size());
    std::vector<std::vector<size_t>> users(plan.steps.size());
    std::vector<std::set<size_t>> dependencies(plan.steps.size());
    std::vector<std::vector<ReplicaKey>> prior_slots(plan.steps.size());
    std::vector<std::vector<ReplicaKey>> retire_on(plan.steps.size());
    std::map<Id,uint64_t> lanes;
    std::set<size_t> ready,active;
    std::map<Id,std::set<size_t>> queues;
    std::vector<Id> order;
    for(auto& [id,d]:devices){(void)d;order.push_back(id);}
    // Feed devices before filling more CPU work; never override
    // dependency, per-device capacity or owner ledger admission.
    std::stable_sort(order.begin(),order.end(),[&](Id a,Id b){
        auto rank=[&](Id id){auto k=devices.at(id)->kind;return k==DeviceKind::cuda?0:k==DeviceKind::dma?1:2;};
        return rank(a)<rank(b);
    });
    auto enqueue=[&](size_t i){
        if(dispatch==DeviceDispatch::queues&&!serialized&&!select)queues[plan.steps[i].device].insert(i);
        else ready.insert(i);
    };
    std::vector<size_t> epoch_of(plan.steps.size());
    std::vector<size_t> epoch_remaining;
    size_t end=0;
    for(size_t e=0;e<plan.epochs.size();e++){
        auto& ep=plan.epochs[e];
        need(ep.first_step==end&&ep.end_step>end&&ep.end_step<=plan.steps.size(),"epoch range");
        epoch_remaining.push_back(ep.end_step-end);
        for(size_t i=end;i<ep.end_step;i++)epoch_of[i]=e;
        end=ep.end_step;
    }
    need(end==plan.steps.size(),"epoch coverage");
    size_t current_epoch=0;
    size_t edges=0;
    std::map<Id,size_t> computes,commits;
    std::map<Id,std::map<uint64_t,size_t>> domains;
    for(size_t i=0;i<plan.steps.size();i++){
        auto& s=plan.steps[i];auto& d=*devices.at(s.device);
        need(s.charge.valid()&&s.charge[Resource::task_slots]&&s.charge[Resource::event_slots],"step credits");
        for(size_t k=0;k<caps.v.size();k++)need(s.charge.v[k]<=caps.v[k],"step capacity");
        auto w=backend.describe(s);
        validate_work(s,w);
        nodes.push_back({ledger.operation(2*i+1),ledger.operation(2*i+2),w,{},false,{},{},{},{},false});auto& n=nodes.back();
        if(trace){auto& t=stats.trace[i];t.task=s.task;t.device=s.device;t.implementation=s.implementation;}
        if(s.kind==StepKind::transfer){
            need(d.kind==DeviceKind::dma&&s.from!=s.to&&s.bytes,"DMA route");
            n.reads.push_back({s.version,s.from});n.writes.push_back({s.version,s.to});
        }else{
            need(d.kind==DeviceKind::cpu||d.kind==DeviceKind::cuda,"compute route");
            if(s.kind==StepKind::commit)need(d.kind==DeviceKind::cpu,"commit route");
            for(auto a:tasks.at(s.task)->semantic.accesses)
                (a.write&&s.kind==StepKind::compute?n.writes:n.reads).push_back({a.data,d.storage});
        }
        if(w.retained){
            need(n.writes.empty(),"internal retained route");
            n.held=std::make_unique<VersionLifetime>(*w.retained,n.op);
        }
        auto dedup=[](auto& a){std::sort(a.begin(),a.end());a.erase(std::unique(a.begin(),a.end()),a.end());};
        dedup(n.reads);dedup(n.writes);
        for(auto k:n.reads)need(replicas.contains(k),"read has no producer");
        for(auto k:n.writes){
            auto [it,ok]=replicas.try_emplace(k);need(ok,"duplicate replica producer");
            it->second.life=std::make_unique<VersionLifetime>(k.first,n.op);it->second.birth=i;
        }
        if(pre_resident&&s.kind==StepKind::compute){
            auto& task=*tasks.at(s.task);
            for(const auto& v:task.variants){
                auto& c=v.capability;auto& target=*devices.at(c.device);
                if(c.device==s.device&&c.implementation==s.implementation)continue;
                if(c.equivalence!=task.equivalence||!eligible(task.semantic,c,caps)||
                   !c.resources[Resource::task_slots]||!c.resources[Resource::event_slots]||
                   (target.kind!=DeviceKind::cpu&&target.kind!=DeviceKind::cuda)||
                   (target.kind==DeviceKind::cuda&&!r.profile.gpu_admitted)||
                   (target.kind==DeviceKind::cpu&&(!c.resources[Resource::cpu_lanes]||c.resources[Resource::cpu_lanes]>target.lanes)))continue;
                Alternative alt{s,{},{}};
                alt.step.device=c.device;alt.step.implementation=c.implementation;alt.step.charge=c.resources;
                bool resident=true;
                for(auto a:task.semantic.accesses){
                    ReplicaKey k{a.data,target.storage};
                    if(!replicas.contains(k)||!replicas.at(k).initial){resident=false;break;}
                    alt.reads.push_back(k);
                }
                if(!resident)continue;
                auto binding=backend.describe_alternative(s,alt.step);if(!binding)continue;
                validate_work(alt.step,*binding);alt.work=*binding;dedup(alt.reads);
                n.alternatives.push_back(std::move(alt));++stats.prepared_alternatives;
            }
        }
        if(s.kind==StepKind::compute)need(computes.emplace(s.task,i).second,"compute identity");
        if(s.kind==StepKind::commit){
            auto& q=tasks.at(s.task)->semantic;
            need(q.commit_domain&&commits.emplace(s.task,i).second&&domains[q.commit_domain].emplace(q.sequence,i).second,"commit identity");
        }
        for(auto j:s.predecessors){
            need(j<i,"ancestry");
            if(execution==DeviceExecution::epoch_barrier||epoch_of[j]==epoch_of[i])dependencies[i].insert(j);
        }
    }
    // Restore exact semantic edges removed with the artificial barrier.
    // Actual replica producer edges include H2D/D2H/D2D, host-visible
    // ordered commits, and the final proof of internal retained work.
    if(execution==DeviceExecution::rolling){
        for(size_t i=0;i<plan.steps.size();++i){
            auto& s=plan.steps[i];auto& dep=dependencies[i];
            for(auto k:nodes[i].reads)if(auto birth=replicas.at(k).birth)dep.insert(*birth);
            if(s.kind==StepKind::compute){
                for(auto d:tasks.at(s.task)->semantic.dependencies){
                    auto pred=computes.at(d.task);
                    if(d.kind==DependencyKind::committed&&commits.contains(d.task))pred=commits.at(d.task);
                    dep.insert(pred);
                }
            }else if(s.kind==StepKind::commit)dep.insert(computes.at(s.task));
        }
        for(auto& [domain,seq]:domains){
            (void)domain;std::optional<size_t> previous;
            for(auto [sequence,i]:seq){(void)sequence;if(previous)dependencies[i].insert(*previous);previous=i;}
        }
    }
    if(pre_resident){
        std::map<ReplicaKey,std::set<size_t>> extra;
        for(size_t i=0;i<nodes.size();++i)for(auto& alt:nodes[i].alternatives)
            for(auto k:alt.reads)extra[k].insert(i);
        for(auto& x:plan.retirements){
            auto it=extra.find({x.version,x.storage});if(it==extra.end())continue;
            x.after.insert(x.after.end(),it->second.begin(),it->second.end());
            std::sort(x.after.begin(),x.after.end());x.after.erase(std::unique(x.after.begin(),x.after.end()),x.after.end());
        }
    }
    std::set<ReplicaKey> obligated;
    std::map<ReplicaKey,const ReplicaRetirement*> obligations;
    for(auto& x:plan.retirements){
        ReplicaKey k{x.version,x.storage};
        need(replicas.contains(k)&&obligated.insert(k).second,"retirement identity");
        obligations.emplace(k,&x);
        auto& v=replicas.at(k);v.remaining=x.after.size();
        for(auto i:x.after){need(i<plan.steps.size(),"retirement step");retire_on[i].push_back(k);}
    }
    need(obligated.size()==replicas.size(),"missing retirements");
    auto retire=[&](ReplicaKey k){
        auto& v=replicas.at(k);need(!v.retired&&!v.remaining,"early retire");
        if(v.life){v.life->seal();v.life->commit();need(v.life->can_retire(),"live reader");v.life->retire();}
        backend.retire(k);v.retired=true;++stats.retired;
    };
    auto lane_charge=[&](const PlanStep& s){return devices.at(s.device)->kind==DeviceKind::cpu?s.charge[Resource::cpu_lanes]:uint64_t(1);};
    try{
        // Restore the full plan-authorized resident + transient budget
        // in the prepare view; actual resident footprint must match.
        auto prepare_r=r;for(size_t k=0;k<caps.v.size();k++)prepare_r.profile.admitted.v[k]+=plan.resident.v[k];
        need(backend.prepare(prepare_r,plan)==plan.resident,"physical resident mismatch");
        if(execution==DeviceExecution::rolling){
            auto certificate=backend.replica_slots();
            need(certificate.size()==replicas.size(),"physical slot coverage");
            std::map<DataVersion,uint64_t> sizes;
            for(auto& d:r.data)sizes.emplace(d.version,d.bytes);
            std::map<uint64_t,std::vector<ReplicaKey>> slots;
            std::set<ReplicaKey> mapped;
            std::map<Id,uint64_t> storage_bytes;
            Credits physical{};
            for(auto& x:certificate){
                need(x.slot&&replicas.contains(x.replica)&&mapped.insert(x.replica).second&&x.bytes==sizes.at(x.replica.first),"invalid physical slot");
                slots[x.slot].push_back(x.replica);
            }
            for(auto& [slot,keys]:slots){
                (void)slot;auto first=keys.front();auto bytes=sizes.at(first.first);
                auto loc=storage.at(first.second);
                need(bytes<=UINT64_MAX-storage_bytes[first.second],"slot byte overflow");
                storage_bytes[first.second]+=bytes;
                auto charge=[&](Resource res){need(bytes<=UINT64_MAX-physical[res],"slot footprint overflow");physical[res]+=bytes;};
                charge(loc==Location::device?Resource::device_bytes:Resource::host_bytes);
                if(loc==Location::pinned)charge(Resource::pinned_bytes);
                for(auto k:keys)need(k.second==first.second&&sizes.at(k.first)==bytes,"slot storage or size mismatch");
                std::sort(keys.begin(),keys.end(),[&](auto a,auto b){return replicas.at(a).birth<replicas.at(b).birth;});
                for(size_t j=1;j<keys.size();++j){
                    auto previous=keys[j-1],next=keys[j];auto birth=replicas.at(next).birth;
                    need(birth.has_value(),"two initial owners of one slot");
                    auto prior_birth=replicas.at(previous).birth;
                    // Initial replicas belong to the first epoch. A slot
                    // certificate can only reuse backing released at a
                    // strictly earlier epoch, never a same-epoch alias.
                    auto e=epoch_of[*birth];
                    need(e>0&&(!prior_birth||epoch_of[*prior_birth]<e),"same epoch physical alias");
                    auto& after=obligations.at(previous)->after;
                    bool released=false;
                    for(size_t ep=0;ep<e;++ep){
                        auto& keys_release=plan.epochs[ep].release;
                        if(std::find(keys_release.begin(),keys_release.end(),previous)!=keys_release.end()){
                            need(std::all_of(after.begin(),after.end(),[&](size_t k){return k<plan.epochs[ep].end_step;}),"slot release before actual obligations");
                            released=true;break;
                        }
                    }
                    need(released,"slot missing prior epoch release");
                    prior_slots[*birth].push_back(previous);
                    for(auto k:after)if(dependencies[*birth].insert(k).second)++stats.alias_edges;
                }
            }
            for(auto& st:r.storage)need(storage_bytes[st.id]<=st.bytes,"physical storage capacity");
            need(physical==plan.resident,"physical slot footprint mismatch");
            stats.physical_slots=slots.size();
        }
        for(size_t i=0;i<dependencies.size();++i){
            need(dependencies[i].size()<=65536-edges,"execution edge budget");edges+=dependencies[i].size();
            for(auto j:dependencies[i]){need(j<i,"execution ancestry");users[j].push_back(i);++degree[i];}
            if(!degree[i])enqueue(i);
        }
        stats.dependency_edges=edges;
        for(auto& [k,v]:replicas)if(!v.remaining){need(v.initial,"unused produced replica");retire(k);}
        stats.setup_ns=ns(started)-stats.planning_ns;
        auto run=Clock::now();auto stamp=[&]{return ns(run)+1;};
        if(trace)for(size_t i=0;i<degree.size();++i)if(!degree[i])stats.trace[i].ready_ns=stamp();
        while(stats.completed_steps<plan.steps.size()){
            bool progress=false;
            auto cpu_epoch=dispatch==DeviceDispatch::queues?backend.cpu_epoch():std::optional<uint64_t>{};
            for(auto it=active.begin();it!=active.end();){
                auto i=*it;auto& n=nodes[i];auto& s=plan.steps[i];
                ++stats.event_polls;auto st=n.event->poll();need(st!=EventStatus::failed,"provider failed");
                if(st!=EventStatus::complete){++it;continue;}
                auto p=n.event->proof();need(p&&p->matches(n.releasing?n.release_op:n.op),"proof identity");
                ++stats.proofs;
                if(!n.releasing){
                    if(trace)stats.trace[i].producer_proof_ns=stamp();
                    for(auto k:n.reads){auto& v=replicas.at(k);if(v.life){v.life->release(n.op,*p);++stats.reader_releases;}}
                }
                if(n.held&&!n.releasing){
                    n.held->publish(*p);n.held->commit();ledger.complete(*n.ticket,*p);
                    n.event.reset();n.held->acquire(n.release_op);n.held->seal();
                    ledger.begin_release(*n.ticket,*n.held,n.release_op);n.releasing=true;
                    if(trace)stats.trace[i].release_submit_ns=stamp();
                    n.event=backend.release(s,n.release_op);need(bool(n.event),"missing retained release event");
                    for(size_t k=0;k<caps.v.size();++k)stats.peak.v[k]=std::max(stats.peak.v[k],ledger.used().v[k]);
                    ++it;progress=true;continue;
                }
                if(trace)stats.trace[i].final_proof_ns=stamp();
                auto elapsed=observe?ns(n.admitted_at):0;
                backend.finalize(s);
                if(n.held){
                    n.held->release(n.release_op,*p);ledger.finish_release(*n.ticket,*p,*n.held);++stats.retained;
                }else{
                    for(auto k:n.writes)replicas.at(k).life->publish(*p);
                    ledger.complete(*n.ticket,*p);
                }
                n.ticket.reset();n.event.reset();n.done=true;++stats.completed_steps;
                lanes[s.device]-=lane_charge(s);
                if(s.kind==StepKind::compute)++stats.computes;
                else if(s.kind==StepKind::commit)++stats.commits;
                else{
                    ++stats.transfers;
                    if(storage.at(s.from)==Location::device){
                        if(storage.at(s.to)==Location::device)stats.d2d+=s.bytes;else stats.d2h+=s.bytes;
                    }else if(storage.at(s.to)==Location::device)stats.h2d+=s.bytes;
                }
                for(auto k:retire_on[i]){auto& v=replicas.at(k);need(v.remaining,"retirement underflow");if(!--v.remaining)retire(k);}
                if(trace)stats.trace[i].done_ns=stamp();
                for(auto j:users[i]){need(degree[j],"dependency underflow");if(!--degree[j]){if(trace)stats.trace[j].ready_ns=stamp();enqueue(j);}}
                auto e=epoch_of[i];need(epoch_remaining[e]&&(execution==DeviceExecution::rolling||e==current_epoch),"epoch proof");
                if(!--epoch_remaining[e])++stats.epochs;
                while(current_epoch<epoch_remaining.size()&&!epoch_remaining[current_epoch])++current_epoch;
                if(observe){
                    auto& d=*devices.at(s.device);auto& q=tasks.at(s.task)->semantic;
                    observe({i,s.kind,d.kind,s.task,q.operation,s.implementation,s.device,s.from,s.to,
                        q.work_items,s.bytes,elapsed,d.lanes,bool(n.held),n.route_cost_version});
                }
                it=active.erase(it);progress=true;
            }
            auto pump=[&](std::set<size_t>& queue,bool per_device){
                size_t cursor=0;
                if(priority){
                    auto t=Clock::now();
                    priority_order.assign(queue.begin(),queue.end());
                    const auto k=std::min(priority->prefix,priority_order.size());
                    auto before=[&](size_t a,size_t b){return rank[a]!=rank[b]?rank[a]>rank[b]:a<b;};
                    if(k>1){
                        ++stats.priority_passes;
                        if(!std::is_sorted(priority_order.begin(),priority_order.begin()+k,before)){
                            std::sort(priority_order.begin(),priority_order.begin()+k,before);
                            ++stats.priority_reorders;
                        }
                    }
                    stats.priority_ns+=ns(t);
                }
                auto it=queue.begin();
                auto advance=[&]{if(priority)++cursor;else ++it;};
                while((priority?cursor<priority_order.size():it!=queue.end())&&(!serialized||active.empty())){
                    auto i=priority?priority_order[cursor]:*it;auto& s=plan.steps[i];auto& n=nodes[i];
                    if(execution==DeviceExecution::epoch_barrier&&epoch_of[i]!=current_epoch)break;
                    ++stats.ready_probes;
                    // Candidate route is local until actual ticket admission.
                    // No queue or replica ownership changes, no new transfers.
                    PlanStep chosen=s;Id chosen_version=0;const Alternative* alternative=nullptr;
                    if(select&&s.kind==StepKind::compute&&(!n.held||!n.alternatives.empty())){
                        auto policy_start=Clock::now();
                        auto& task=*tasks.at(s.task);auto proposal=select(s,task.variants);
                        if(proposal){
                            auto v=std::find_if(task.variants.begin(),task.variants.end(),[&](const Variant& x){
                                return x.capability.device==proposal->device&&x.capability.implementation==proposal->implementation;
                            });
                            for(auto& alt:n.alternatives)if(alt.step.device==proposal->device&&alt.step.implementation==proposal->implementation)alternative=&alt;
                            bool valid=proposal->cost_version&&v!=task.variants.end();
                            if(valid&&alternative){chosen=alternative->step;valid=backend.can_rebind(s,chosen);}
                            else if(valid&&!n.held){
                                valid=v->capability.equivalence==task.equivalence&&v->capability.resources==s.charge&&
                                    eligible(task.semantic,v->capability,caps)&&devices.contains(proposal->device)&&
                                    devices.at(proposal->device)->storage==devices.at(s.device)->storage&&
                                    devices.at(proposal->device)->kind==devices.at(s.device)->kind;
                                if(valid){
                                    chosen.device=proposal->device;chosen.implementation=proposal->implementation;
                                    if((chosen.device!=s.device||chosen.implementation!=s.implementation)&&!backend.can_rebind(s,chosen))valid=false;
                                }
                            }else valid=false;
                            if(valid)chosen_version=proposal->cost_version;
                            else{chosen=s;alternative=nullptr;++stats.route_rejections;}
                        }
                                            stats.route_policy_ns+=ns(policy_start);
                    }
                    if(alternative&&(lane_charge(chosen)>devices.at(chosen.device)->lanes-lanes[chosen.device]||!backend.available(chosen))){
                        alternative=nullptr;chosen=s;chosen_version=0;
                    }
                    auto charge=lane_charge(chosen);
                    auto remaining=devices.at(chosen.device)->lanes-lanes[chosen.device];
                    if(charge>remaining||!backend.available(chosen)){
                        ++stats.denials;
                        // Saturation is a device property, not a reason
                        // to repeatedly probe every task on that device.
                        if(per_device&&!remaining)break;
                        advance();continue;
                    }
                    for(auto k:prior_slots[i])need(replicas.at(k).retired,"physical predecessor not retired");
                    // Alternative lifetime is constructed before admission;
                    // a denied ticket never mutates the chosen physical route.
                    std::unique_ptr<VersionLifetime> candidate_held;
                    if(alternative&&alternative->work.retained)candidate_held=std::make_unique<VersionLifetime>(*alternative->work.retained,n.op);
                    auto& work=alternative?alternative->work:n.work;
                    auto* held=alternative?candidate_held.get():n.held.get();
                    auto ticket=held?ledger.admit_retained(work.work,work.kept,work.release,*held):ledger.admit(work.work,n.op);
                    if(!ticket){++stats.denials;advance();continue;}
                    n.ticket=*ticket;
                    if(alternative){n.work=work;n.held=std::move(candidate_held);n.reads=alternative->reads;}
                    if(chosen.device!=s.device||chosen.implementation!=s.implementation){
                        ++stats.route_changes;stats.live_at_route_change+=active.size();
                        if(devices.at(chosen.device)->storage!=devices.at(s.device)->storage)++stats.cross_storage_changes;
                        s=std::move(chosen);
                        if(trace){stats.trace[i].device=s.device;stats.trace[i].implementation=s.implementation;}
                    }
                    n.route_cost_version=chosen_version;
                    for(auto k:n.reads){auto& v=replicas.at(k);need(!v.retired&&(v.initial||(v.life&&v.life->available())),"read unavailable replica");if(v.life)v.life->acquire(n.op);}
                    for(auto k:n.writes)need(!replicas.at(k).retired,"retired write");
                    if(trace)stats.trace[i].admit_ns=stamp();
                    auto t=Clock::now();if(observe)n.admitted_at=t;n.event=backend.submit(s,n.op,tasks.at(s.task)->semantic.accesses);stats.dispatch_ns+=ns(t);
                    need(bool(n.event),"missing provider event");lanes[s.device]+=charge;active.insert(i);
                    if(epoch_of[i]>current_epoch)++stats.cross_epoch_launches;
                    stats.peak_active=std::max<uint64_t>(stats.peak_active,active.size());
                    for(size_t k=0;k<caps.v.size();k++)stats.peak.v[k]=std::max(stats.peak.v[k],ledger.used().v[k]);
                    if(priority){queue.erase(i);++cursor;}else it=queue.erase(it);
                    progress=true;
                }
            };
            if(dispatch==DeviceDispatch::queues&&!serialized&&!select)
                for(auto id:order)pump(queues[id],true);
            else pump(ready,false);
            if(!progress&&stats.completed_steps<plan.steps.size()){
                need(!active.empty(),"no progress");auto t=Clock::now();
                // If every outstanding event is a real CPU worker,
                // wait on its completion epoch rather than poll. In
                // mixed mode continue bounded device polling; never
                // block CPU notification while a GPU event may advance.
                bool only_cpu=std::all_of(active.begin(),active.end(),[&](size_t i){
                    auto& s=plan.steps[i];return s.kind==StepKind::compute&&devices.at(s.device)->kind==DeviceKind::cpu;
                });
                if(cpu_epoch&&only_cpu){backend.wait_cpu(*cpu_epoch);++stats.cpu_waits;}
                else std::this_thread::sleep_for(std::chrono::microseconds(10));
                stats.wait_ns+=ns(t);
            }
        }
        stats.wall_ns=ns(run);
        need(current_epoch==plan.epochs.size()&&active.empty()&&ledger.live()==0&&ledger.used()==Credits{}&&stats.retired==replicas.size(),"terminal accounting");
        stats.terminal=ledger.used();backend.finish();return stats;
    }catch(...){
        bool stopped=true;
        for(auto& n:nodes)if(n.event)stopped=n.event->quiesce()&&stopped;
        for(auto& n:nodes){if(n.ticket)ledger.quarantine(*n.ticket);if(n.held)n.held->quarantine();}
        for(auto& [k,v]:replicas)if(v.life)v.life->quarantine();
        stopped=backend.abort()&&stopped;
        if(!stopped)std::throw_with_nested(std::runtime_error("device backend abort not certified"));
        throw;
    }
}
DevicePlanStats execute_device_plan(PlanRequest r,uint64_t control,DevicePlanBackend& backend,bool serialized,DeviceDispatch dispatch,bool trace,DeviceExecution execution,DeviceObserver observe,DeviceRouteSelector select){
    return execute_device_plan_impl(r,control,backend,serialized,dispatch,trace,execution,std::move(observe),std::move(select),nullptr);
}
DevicePlanStats execute_device_plan_checked(PlanRequest r,uint64_t control,const ExecutionPlan& expected,DevicePlanBackend& backend,bool serialized,DeviceDispatch dispatch,bool trace,DeviceExecution execution,DeviceObserver observe){
    return execute_device_plan_impl(r,control,backend,serialized,dispatch,trace,execution,std::move(observe),{},&expected);
}
DevicePlanStats execute_device_plan_prioritized(PlanRequest r,uint64_t control,const ExecutionPlan& expected,
    DevicePlanBackend& backend,DeviceReadyPriority priority,bool trace,DeviceObserver observe){
    return execute_device_plan_impl(r,control,backend,false,DeviceDispatch::queues,trace,DeviceExecution::rolling,
        std::move(observe),{},&expected,&priority);
}
}

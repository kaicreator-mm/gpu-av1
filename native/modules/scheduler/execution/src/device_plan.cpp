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
};
struct Node{
    Operation op,release_op;
    DeviceWork work;
    std::unique_ptr<VersionLifetime> held;
    bool releasing{};
    std::optional<Ticket> ticket;
    std::unique_ptr<CompletionEvent> event;
    std::vector<ReplicaKey> reads,writes;
    bool done{};
};
}
DevicePlanStats execute_device_plan(PlanRequest r,uint64_t control,DevicePlanBackend& backend,bool serialized,DeviceDispatch dispatch,bool trace){
    auto started=Clock::now();DevicePlanStats stats;
    auto& caps=r.profile.admitted;
    need(control<caps[Resource::host_bytes]&&caps[Resource::pinned_bytes]<=caps[Resource::host_bytes]-control,"precharged frontier");
    caps[Resource::host_bytes]-=control;
    auto plan=generate_plan(r);stats.planning_ns=ns(started);
    need(plan.status==PlanStatus::ok&&!plan.epochs.empty()&&!plan.steps.empty(),"no legal device plan");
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
    std::set<DataVersion> held_ids;
    std::vector<Node> nodes;nodes.reserve(plan.steps.size());
    std::vector<size_t> degree(plan.steps.size());
    std::vector<std::vector<size_t>> users(plan.steps.size());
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
        if(dispatch==DeviceDispatch::queues&&!serialized)queues[plan.steps[i].device].insert(i);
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
    for(size_t i=0;i<plan.steps.size();i++){
        auto& s=plan.steps[i];auto& d=*devices.at(s.device);
        need(s.charge.valid()&&s.charge[Resource::task_slots]&&s.charge[Resource::event_slots],"step credits");
        for(size_t k=0;k<caps.v.size();k++)need(s.charge.v[k]<=caps.v[k],"step capacity");
        auto w=backend.describe(s);
        need(w.work.valid()&&w.kept.valid()&&w.release.valid()&&w.work[Resource::task_slots]&&w.work[Resource::event_slots],"route credits");
        for(size_t k=0;k<caps.v.size();++k){
            need(w.kept.v[k]<=w.work.v[k]&&w.release.v[k]<=UINT64_MAX-w.kept.v[k]&&
                std::max(w.work.v[k],w.kept.v[k]+w.release.v[k])==s.charge.v[k],"route charge mismatch");
        }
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
            need(s.kind==StepKind::compute&&n.writes.empty()&&w.retained->session&&w.retained->object&&w.retained->version&&
                 held_ids.insert(*w.retained).second&&w.release[Resource::task_slots]&&w.release[Resource::event_slots],"internal retained route");
            for(auto& d:r.data)need(d.version!=*w.retained,"retained version aliases graph");
            n.held=std::make_unique<VersionLifetime>(*w.retained,n.op);
        }else need(w.kept==Credits{}&&w.release==Credits{},"ordinary route retention");
        auto dedup=[](auto& a){std::sort(a.begin(),a.end());a.erase(std::unique(a.begin(),a.end()),a.end());};
        dedup(n.reads);dedup(n.writes);
        for(auto k:n.reads)need(replicas.contains(k),"read has no producer");
        for(auto k:n.writes){
            auto [it,ok]=replicas.try_emplace(k);need(ok,"duplicate replica producer");
            it->second.life=std::make_unique<VersionLifetime>(k.first,n.op);
        }
        need(s.predecessors.size()<=65536-edges,"edge budget");edges+=s.predecessors.size();
        for(auto j:s.predecessors){need(j<i,"ancestry");users[j].push_back(i);++degree[i];}
        if(!degree[i])enqueue(i);
    }
    std::set<ReplicaKey> obligated;
    for(auto& x:plan.retirements){
        ReplicaKey k{x.version,x.storage};
        need(replicas.contains(k)&&obligated.insert(k).second,"retirement identity");
        auto& v=replicas.at(k);v.remaining=x.after.size();
        for(auto i:x.after){need(i<plan.steps.size(),"retirement step");retire_on[i].push_back(k);}
    }
    need(obligated.size()==replicas.size(),"missing retirements");stats.dependency_edges=edges;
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
                auto e=epoch_of[i];need(e==current_epoch&&epoch_remaining[e],"epoch proof");
                if(!--epoch_remaining[e]){++current_epoch;++stats.epochs;}
                it=active.erase(it);progress=true;
            }
            auto pump=[&](std::set<size_t>& queue,bool per_device){
                for(auto it=queue.begin();it!=queue.end()&&(!serialized||active.empty());){
                    auto i=*it;auto& s=plan.steps[i];auto& n=nodes[i];auto charge=lane_charge(s);
                    if(epoch_of[i]!=current_epoch)break;
                    ++stats.ready_probes;
                    auto remaining=devices.at(s.device)->lanes-lanes[s.device];
                    if(charge>remaining||!backend.available(s)){
                        ++stats.denials;
                        // Saturation is a device property, not a reason
                        // to repeatedly probe every task on that device.
                        if(per_device&&!remaining)break;
                        ++it;continue;
                    }
                    auto ticket=n.held?ledger.admit_retained(n.work.work,n.work.kept,n.work.release,*n.held):ledger.admit(n.work.work,n.op);
                    if(!ticket){++stats.denials;++it;continue;}
                    n.ticket=*ticket;
                    for(auto k:n.reads){auto& v=replicas.at(k);need(!v.retired&&(v.initial||(v.life&&v.life->available())),"read unavailable replica");if(v.life)v.life->acquire(n.op);}
                    for(auto k:n.writes)need(!replicas.at(k).retired,"retired write");
                    if(trace)stats.trace[i].admit_ns=stamp();
                    auto t=Clock::now();n.event=backend.submit(s,n.op,tasks.at(s.task)->semantic.accesses);stats.dispatch_ns+=ns(t);
                    need(bool(n.event),"missing provider event");lanes[s.device]+=charge;active.insert(i);
                    stats.peak_active=std::max<uint64_t>(stats.peak_active,active.size());
                    for(size_t k=0;k<caps.v.size();k++)stats.peak.v[k]=std::max(stats.peak.v[k],ledger.used().v[k]);
                    it=queue.erase(it);progress=true;
                }
            };
            if(dispatch==DeviceDispatch::queues&&!serialized)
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
}

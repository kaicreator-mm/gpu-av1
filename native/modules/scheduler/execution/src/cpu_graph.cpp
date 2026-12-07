#include "hetero/cpu_graph.hpp"
#include <algorithm>
#include <chrono>
#include <limits>
#include <map>
#include <set>
#include <stdexcept>
namespace hetero {
namespace {
using Clock=std::chrono::steady_clock;
uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
void need(bool b,const char* msg){if(!b)throw std::logic_error(msg);}
struct Immediate final:CompletionEvent {
    explicit Immediate(const Operation& op):CompletionEvent(op){}
    EventStatus poll()override{return EventStatus::complete;}
    bool quiesce()noexcept override{return true;}
};
struct Block {
    size_t offset{},bytes{};
    std::unique_ptr<VersionLifetime> lifetime;
    bool initial{},sealed{},retired{};
    size_t remaining{};
};
struct Node {
    Operation op;
    std::optional<Ticket> ticket;
    std::unique_ptr<CompletionEvent> event;
    bool done{};
    Clock::time_point ready_at{};
};
}
GraphStats execute_cpu_graph(PlanRequest r,uint64_t overhead,std::span<const GraphInput> inputs,
                             std::vector<GraphImplementation> impl,GraphCommit commit,GraphExecution mode){
    GraphStats stats;
    auto start=Clock::now();
    auto& caps=r.profile.admitted;
    need(r.storage.size()==1&&r.storage[0].location==Location::host&&r.devices.size()==1&&
         r.devices[0].kind==DeviceKind::cpu&&r.devices[0].storage==r.storage[0].id&&
         r.devices[0].lanes==r.profile.cpu_ids.size()&&
         r.devices[0].lanes==caps[Resource::cpu_lanes]&&!r.profile.gpu_admitted&&
         !caps[Resource::pinned_bytes]&&!caps[Resource::device_bytes]&&!caps[Resource::scratch_bytes]&&
         r.links.empty(),"unsupported CPU graph profile");
    need(overhead&&overhead<caps[Resource::host_bytes],"missing control reservation");
    caps[Resource::host_bytes]-=overhead;
    auto plan=generate_plan(r);stats.planning_ns=ns(start);
    need(plan.status==PlanStatus::ok&&!plan.epochs.empty(),"no legal CPU plan");
    need(plan.resident[Resource::host_bytes]<=caps[Resource::host_bytes],"resident capacity");
    stats.resident_bytes=plan.resident[Resource::host_bytes];
    // Metadata and fixed arena layout prepared before worker startup.
    // Rolling mode replaces epoch barriers only with reconstructed
    // semantic and exact overlapping-range retirement dependencies.
    std::map<DataVersion,Block> blocks;
    std::map<Id,const PlanTask*> tasks;
    std::set<Id> registered;
    for(auto& x:impl)need(x.id&&x.run&&registered.insert(x.id).second,"implementation registration");
    size_t access_max=1;
    for(auto& t:r.tasks){
        need(tasks.emplace(t.semantic.task,&t).second,"task identity");
        access_max=std::max(access_max,t.semantic.accesses.size());
    }
    for(auto& d:r.data){
        need(d.sealed_ephemeral&&d.bytes<=SIZE_MAX&&d.bytes<=stats.resident_bytes,"sealed bounded storage only");
        auto [it,ok]=blocks.try_emplace(d.version);need(ok,"data identity");
        auto& b=it->second;b.bytes=size_t(d.bytes);b.sealed=d.sealed_ephemeral;
        b.initial=!d.initial_locations.empty();
        need(d.bytes<=UINT64_MAX-stats.logical_version_bytes,"logical bytes overflow");
        stats.logical_version_bytes+=d.bytes;
    }
    // Deterministic first-fit over the complete set of currently live
    // ranges. All aliases cross explicit, actual epoch proof barriers.
    // Fragmentation can make the physical arena larger than the logical
    // resident peak; charge its full high-water, or reject before launch.
    std::map<size_t,size_t> occupied;
    std::set<DataVersion> allocated,retired;
    std::map<DataVersion,const ReplicaRetirement*> obligations;
    for(auto& x:plan.retirements)
        need(x.storage==r.storage[0].id&&obligations.emplace(x.version,&x).second,"retirement identity");
    // Disjoint intervals of the most recent logical occupant of each
    // byte, including retired ones. Older owners are transitively
    // ordered through that occupant's producer and retirement proofs.
    std::map<size_t,std::pair<size_t,DataVersion>> last_ranges;
    std::map<DataVersion,std::vector<DataVersion>> alias_versions;
    auto split_range=[&](size_t at){
        auto it=last_ranges.upper_bound(at);
        if(it==last_ranges.begin())return;
        --it;
        if(it->first<at&&at<it->second.first){
            auto tail=it->second;it->second.first=at;
            last_ranges.emplace(at,tail);
        }
    };
    std::map<DataVersion,std::vector<size_t>> alias_deps;
    const auto limit=std::min<uint64_t>(r.storage[0].bytes,caps[Resource::host_bytes]);
    auto allocate=[&](DataVersion v){
        auto& b=blocks.at(v);need(allocated.insert(v).second,"duplicate arena allocation");
        size_t off=0;
        for(auto [pos,len]:occupied){
            if(b.bytes<=pos-off)break;
            off=pos+len;
        }
        need(off<=limit&&b.bytes<=limit-off&&b.bytes<=SIZE_MAX-off,"arena capacity/fragmentation");
        b.offset=off;need(occupied.emplace(off,b.bytes).second,"arena overlap");
        stats.arena_bytes=std::max<uint64_t>(stats.arena_bytes,off+b.bytes);
        if(mode==GraphExecution::rolling){
            auto end=off+b.bytes;split_range(off);split_range(end);
            auto first=last_ranges.lower_bound(off),last=last_ranges.lower_bound(end);
            auto& deps=alias_deps[v];auto& versions=alias_versions[v];
            for(auto it=first;it!=last;++it){
                auto prior=it->second.second;
                need(!b.initial&&retired.contains(prior),"overlap with live version");
                versions.push_back(prior);
            }
            std::sort(versions.begin(),versions.end());
            versions.erase(std::unique(versions.begin(),versions.end()),versions.end());
            for(auto prior:versions){
                auto& after=obligations.at(prior)->after;
                need(after.size()<=65536-deps.size(),"alias dependency budget");
                deps.insert(deps.end(),after.begin(),after.end());
            }
            std::sort(deps.begin(),deps.end());
            deps.erase(std::unique(deps.begin(),deps.end()),deps.end());
            last_ranges.erase(first,last);last_ranges.emplace(off,std::make_pair(end,v));
        }
    };
    for(auto& [v,b]:blocks)if(b.initial)allocate(v);
    size_t previous=0;
    std::vector<size_t> epoch_of(plan.steps.size());
    for(size_t e=0;e<plan.epochs.size();++e){
        auto& epoch=plan.epochs[e];
        need(epoch.first_step==previous&&epoch.end_step>previous&&epoch.end_step<=plan.steps.size(),"epoch range");
        for(size_t i=epoch.first_step;i<epoch.end_step;++i){
            epoch_of[i]=e;
            auto& step=plan.steps[i];
            for(auto a:tasks.at(step.task)->semantic.accesses){
                if(step.kind==StepKind::compute&&a.write){allocate(a.data);}
                else need(allocated.contains(a.data)&&!retired.contains(a.data),"use outside lifetime");
            }
        }
        uint64_t live=0;for(auto [off,len]:occupied){(void)off;live+=len;}
        need(live==epoch.resident[Resource::host_bytes],"epoch resident identity");
        for(auto [v,storage]:epoch.release){
            need(storage==r.storage[0].id&&allocated.contains(v)&&retired.insert(v).second,"epoch release identity");
            auto& b=blocks.at(v);
            auto& proof=*obligations.at(v);
            need(std::all_of(proof.after.begin(),proof.after.end(),[&](size_t i){return i<epoch.end_step;}),"early planned retirement");
            need(occupied.erase(b.offset)==1,"arena release identity");
        }
        previous=epoch.end_step;
    }
    need(previous==plan.steps.size()&&allocated.size()==blocks.size()&&retired==allocated&&occupied.empty(),"complete arena layout");
    need(stats.arena_bytes<=caps[Resource::host_bytes],"arena authority");
    caps[Resource::host_bytes]-=stats.arena_bytes;
    stats.reused_bytes=stats.logical_version_bytes-stats.arena_bytes;
    std::vector<std::byte> arena(size_t(stats.arena_bytes));
    auto bytes=[&](const Block& b){return std::span(arena).subspan(b.offset,b.bytes);};
    std::set<DataVersion> copied;
    for(auto& in:inputs){
        auto& b=blocks.at(in.version);
        need(b.initial&&copied.insert(in.version).second&&in.bytes.size()==b.bytes,"initial input identity");
        std::copy(in.bytes.begin(),in.bytes.end(),bytes(b).begin());stats.copied_input_bytes+=in.bytes.size();
    }
    for(auto& [id,b]:blocks)if(b.initial)need(copied.contains(id),"missing initial input");
    CreditLedger ledger(caps);
    std::vector<Node> nodes;nodes.reserve(plan.steps.size());
    std::vector<size_t> degree(plan.steps.size());
    std::vector<std::vector<size_t>> users(plan.steps.size());
    std::set<size_t> ready_compute,ready_commit,active;
    // Derive precise semantics for the supported CPU-only profile;
    // do not subtract planner edges blindly (a barrier may also be a
    // necessary data/commit dependency). Each edge must point backward.
    std::map<Id,size_t> compute_step,commit_step;
    std::map<DataVersion,size_t> writer;
    std::map<Id,std::map<uint64_t,size_t>> domains;
    for(size_t i=0;i<plan.steps.size();++i){
        auto& s=plan.steps[i];auto& q=tasks.at(s.task)->semantic;
        if(s.kind==StepKind::compute){
            need(compute_step.emplace(s.task,i).second,"compute identity");
            for(auto a:q.accesses)if(a.write)need(writer.emplace(a.data,i).second,"writer identity");
        }else{
            need(s.kind==StepKind::commit&&q.commit_domain&&commit_step.emplace(s.task,i).second,"commit identity");
            need(domains[q.commit_domain].emplace(q.sequence,i).second,"domain identity");
        }
    }
    std::map<size_t,size_t> prior_commit;
    for(auto& [domain,seq]:domains){
        (void)domain;size_t prior=SIZE_MAX;
        for(auto [order,i]:seq){(void)order;if(prior!=SIZE_MAX)prior_commit.emplace(i,prior);prior=i;}
    }
    std::vector<std::vector<DataVersion>> retire_on(plan.steps.size());
    for(auto& [v,x]:obligations){
        blocks.at(v).remaining=x->after.size();
        for(auto i:x->after){need(i<plan.steps.size(),"retirement step");retire_on[i].push_back(v);}
    }
    size_t edge_count=0;
    for(size_t i=0;i<plan.steps.size();i++){
        auto& s=plan.steps[i];auto& q=tasks.at(s.task)->semantic;
        need(s.charge[Resource::cpu_lanes]==1&&s.charge[Resource::task_slots]==1&&
             s.charge[Resource::event_slots]==1&&s.charge.valid()&&
             (s.kind==StepKind::commit||s.kind==StepKind::compute),"unsupported step charge");
        for(size_t k=0;k<caps.v.size();k++)need(s.charge.v[k]<=caps.v[k],"step cannot fit transient envelope");
        nodes.push_back({ledger.operation(i+1),{},{},false,{}});
        if(s.kind==StepKind::compute){
            need(registered.contains(s.implementation),"missing implementation");
            for(auto a:q.accesses)if(a.write){
                auto& b=blocks.at(a.data);need(!b.initial&&!b.lifetime,"single producer");
                b.lifetime=std::make_unique<VersionLifetime>(a.data,nodes.back().op);
            }
        }else need(bool(commit),"missing commit handler");
        std::set<size_t> deps;
        if(mode==GraphExecution::epoch_barrier)deps.insert(s.predecessors.begin(),s.predecessors.end());
        else if(s.kind==StepKind::compute){
            for(auto dep:q.dependencies){
                auto k=compute_step.at(dep.task);
                if(dep.kind==DependencyKind::committed&&commit_step.contains(dep.task))k=commit_step.at(dep.task);
                deps.insert(k);
            }
            for(auto a:q.accesses){
                if(!a.write&&writer.contains(a.data))deps.insert(writer.at(a.data));
                if(a.write)for(auto k:alias_deps.at(a.data))if(deps.insert(k).second)++stats.alias_edges;
            }
        }else{
            deps.insert(compute_step.at(s.task));
            for(auto a:q.accesses)if(writer.contains(a.data))deps.insert(writer.at(a.data));
            if(prior_commit.contains(i))deps.insert(prior_commit.at(i));
        }
        need(deps.size()<=65536-edge_count,"execution edge budget");edge_count+=deps.size();
        for(auto p:deps){need(p<i,"plan ancestry");users[p].push_back(i);++degree[i];}
        if(!degree[i])(s.kind==StepKind::commit?ready_commit:ready_compute).insert(i);
    }
    for(auto& [id,b]:blocks)need(b.initial||bool(b.lifetime),"missing producer");
    // No map mutation after worker startup. Worker callbacks receive only
    // the declared subranges, output writes and immutable input reads.
    auto views=[&](std::span<const DataAccess> accesses,bool committing){
        std::vector<GraphAccess> result;result.reserve(accesses.size());
        for(auto a:accesses){
            auto& b=blocks.at(a.data);
            auto region=bytes(b).subspan(a.offset,a.bytes);
            if(a.write&&!committing)result.push_back({a.data,{},region});
            else result.push_back({a.data,region,{}});
        }
        return result;
    };
    std::vector<CpuImplementation> handlers;
    for(auto& x:impl)handlers.push_back({x.id,[&,fn=std::move(x.run)](int cpu,std::span<const DataAccess> a,std::span<const std::byte>){
        auto v=views(a,false);fn(cpu,v);
    }});
    CpuProvider provider(r.profile,{size_t(std::min(caps[Resource::task_slots],caps[Resource::event_slots])),1,access_max},std::move(handlers));
    auto readers=[&](size_t i){
        auto& s=plan.steps[i];std::set<DataVersion> out;
        for(auto a:tasks.at(s.task)->semantic.accesses)
            if((!a.write||s.kind==StepKind::commit)&&!blocks.at(a.data).initial)out.insert(a.data);
        return out;
    };
    std::vector<size_t> epoch_pending;
    for(auto& e:plan.epochs)epoch_pending.push_back(e.end_step-e.first_step);
    size_t oldest=0;
    auto retire=[&](DataVersion v){
        auto t=Clock::now();auto& b=blocks.at(v);
        need(!b.retired&&!b.remaining,"retirement obligation");
        if(b.lifetime){b.lifetime->seal();need(b.lifetime->can_retire(),"live reader");b.lifetime->retire();}
        b.retired=true;++stats.retired;stats.retirement_ns+=ns(t);
    };
    for(auto& [v,b]:blocks)if(!b.remaining){need(b.initial,"missing produced obligation");retire(v);}
    auto complete=[&](size_t i,const CompletionProof& proof){
        auto& s=plan.steps[i];auto& n=nodes[i];auto& q=tasks.at(s.task)->semantic;
        need(proof.matches(n.op)&&n.ticket&&!n.done,"completion identity");
        for(auto v:readers(i)){blocks.at(v).lifetime->release(n.op,proof);++stats.reader_releases;}
        for(auto a:q.accesses)if(a.write){
            auto& life=*blocks.at(a.data).lifetime;
            if(s.kind==StepKind::compute)life.publish(proof);
            if(s.kind==StepKind::commit||!q.commit_domain)life.commit();
        }
        ledger.complete(*n.ticket,proof);n.ticket.reset();n.done=true;
        ++stats.proofs;
        if(s.kind==StepKind::compute)++stats.computed;else ++stats.committed;
        auto e=epoch_of[i];need(epoch_pending[e]>0,"epoch completion underflow");--epoch_pending[e];
        for(auto v:retire_on[i]){
            auto& b=blocks.at(v);need(b.remaining>0,"retirement underflow");
            if(!--b.remaining){
                if(epoch_pending[e])++stats.early_retirements;
                retire(v);
            }
        }
        if(!epoch_pending[e])++stats.epochs;
        while(oldest<epoch_pending.size()&&!epoch_pending[oldest])++oldest;
        for(auto u:users[i]){
            need(degree[u]>0,"dependency underflow");
            if(!--degree[u]){nodes[u].ready_at=Clock::now();(plan.steps[u].kind==StepKind::commit?ready_commit:ready_compute).insert(u);}
        }
    };
    auto acquire=[&](size_t i){
        for(auto a:tasks.at(plan.steps[i].task)->semantic.accesses)need(!blocks.at(a.data).retired,"access retired version");
        for(auto v:readers(i))blocks.at(v).lifetime->acquire(nodes[i].op);
    };
    // Hold arena and all version objects until provider quiescence.
    // The full arena is precharged, so retained CPU data cannot consume
    // the independent transient credits required by future readers.
    auto allowed=[&](size_t i){return mode==GraphExecution::rolling||epoch_of[i]==oldest;};
    auto begin=[&](size_t i){
        auto& n=nodes[i];auto waited=ns(n.ready_at);
        stats.ready_wait_ns+=waited;stats.max_ready_wait_ns=std::max(stats.max_ready_wait_ns,waited);
        if(epoch_of[i]>oldest)++stats.cross_epoch_launches;
        if(plan.steps[i].kind==StepKind::compute)
            for(auto a:tasks.at(plan.steps[i].task)->semantic.accesses)if(a.write){
                auto& b=blocks.at(a.data);need(!b.retired,"retired output");
                if(mode==GraphExecution::rolling){
                    for(auto k:alias_deps.at(a.data))need(nodes[k].done,"unproven alias");
                    for(auto v:alias_versions.at(a.data))need(blocks.at(v).retired,"alias not retired");
                }
                auto region=bytes(b);std::fill(region.begin(),region.end(),std::byte{});
                stats.zeroed_output_bytes+=region.size();
            }
    };
    for(auto i:ready_compute)nodes[i].ready_at=Clock::now();
    for(auto i:ready_commit)nodes[i].ready_at=Clock::now();
    stats.setup_ns=ns(start)-stats.planning_ns;
    try{
        while(stats.proofs<plan.steps.size()){
            bool progress=false;
            auto epoch=provider.completion_epoch();
            for(auto it=active.begin();it!=active.end();){
                auto i=*it;auto& n=nodes[i];
                auto status=n.event->poll();need(status!=EventStatus::failed,"CPU operation failed");
                if(status!=EventStatus::complete){++it;continue;}
                auto proof=n.event->proof();need(bool(proof),"missing actual proof");
                complete(i,*proof);n.event.reset();it=active.erase(it);progress=true;
            }
            // Ready commits have priority over new compute; unrelated
            // blocked commits are not in this set at all.
            while(!ready_commit.empty()&&allowed(*ready_commit.begin())){
                auto i=*ready_commit.begin();auto& s=plan.steps[i];auto& n=nodes[i];
                auto ticket=ledger.admit(s.charge,n.op);
                if(!ticket){++stats.credit_denials;break;}
                n.ticket=*ticket;begin(i);acquire(i);
                auto v=views(tasks.at(s.task)->semantic.accesses,true);commit(s.task,v);
                Immediate event(n.op);auto proof=event.proof();need(bool(proof),"owner commit proof");
                ready_commit.erase(i);complete(i,*proof);progress=true;
            }
            for(auto it=ready_compute.begin();it!=ready_compute.end()&&allowed(*it)&&provider.available();){
                auto i=*it;auto& s=plan.steps[i];auto& n=nodes[i];
                auto ticket=ledger.admit(s.charge,n.op);
                if(!ticket){++stats.credit_denials;++it;continue;}
                n.ticket=*ticket;begin(i);acquire(i);auto t=Clock::now();
                n.event=provider.submit({s.implementation,n.op,tasks.at(s.task)->semantic.accesses,{}});
                stats.dispatch_ns+=ns(t);active.insert(i);stats.peak_live=std::max<uint64_t>(stats.peak_live,active.size());
                it=ready_compute.erase(it);progress=true;
            }
            if(!progress&&stats.proofs<plan.steps.size()){
                need(!active.empty(),"no actual progress with remaining tasks");
                ++stats.waits;auto t=Clock::now();provider.wait_completion(epoch);stats.wait_ns+=ns(t);
            }
        }
        need(active.empty()&&stats.epochs==plan.epochs.size()&&stats.retired==blocks.size()&&ledger.live()==0&&ledger.used()==Credits{},"terminal accounting");
        stats.terminal=ledger.used();stats.provider=provider.stats();stats.wall_ns=ns(start);return stats;
    }catch(...){
        // Keep all backing alive through provider destruction, even if
        // an operation fails or cannot certify successful completion.
        for(auto& n:nodes)if(n.event)n.event->quiesce();
        for(auto& n:nodes)if(n.ticket)ledger.quarantine(*n.ticket);
        for(auto& [id,b]:blocks)if(b.lifetime)b.lifetime->quarantine();
        throw;
    }
}
}

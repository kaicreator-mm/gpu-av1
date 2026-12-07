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
    std::vector<std::byte> bytes;
    std::unique_ptr<VersionLifetime> lifetime;
    bool initial{},sealed{};
};
struct Node {
    Operation op;
    std::optional<Ticket> ticket;
    std::unique_ptr<CompletionEvent> event;
    bool done{};
};
}
GraphStats execute_cpu_graph(PlanRequest r,uint64_t overhead,std::span<const GraphInput> inputs,
                             std::vector<GraphImplementation> impl,GraphCommit commit){
    GraphStats stats;
    auto start=Clock::now();
    auto& caps=r.profile.admitted;
    need(r.storage.size()==1&&r.storage[0].location==Location::host&&r.devices.size()==1&&
         r.devices[0].kind==DeviceKind::cpu&&r.devices[0].storage==r.storage[0].id&&
         r.devices[0].lanes==r.profile.cpu_ids.size()&&
         r.devices[0].lanes==caps[Resource::cpu_lanes]&&!r.profile.gpu_admitted&&
         !caps[Resource::pinned_bytes]&&!caps[Resource::device_bytes]&&!caps[Resource::scratch_bytes]&&
         r.links.empty()&&!r.limits.epoch_tasks,"unsupported CPU graph profile");
    need(overhead&&overhead<caps[Resource::host_bytes],"missing control reservation");
    caps[Resource::host_bytes]-=overhead;
    auto plan=generate_plan(r);stats.planning_ns=ns(start);
    need(plan.status==PlanStatus::ok&&plan.epochs.size()==1,"no legal single-epoch CPU plan");
    need(plan.resident[Resource::host_bytes]<=caps[Resource::host_bytes],"resident capacity");
    caps[Resource::host_bytes]-=plan.resident[Resource::host_bytes];
    stats.resident_bytes=plan.resident[Resource::host_bytes];
    // All output buffers exist before any work is admitted. No retained
    // output competes with the transient work needed by its consumers.
    std::map<DataVersion,Block> blocks;
    std::map<Id,const PlanTask*> tasks;
    std::set<Id> registered;
    for(auto& x:impl)need(x.id&&x.run&&registered.insert(x.id).second,"implementation registration");
    size_t access_max=1;
    for(auto& t:r.tasks){
        need(tasks.emplace(t.semantic.task,&t).second,"task identity");
        access_max=std::max(access_max,t.semantic.accesses.size());
    }
    uint64_t total=0;
    for(auto& d:r.data){
        need(d.sealed_ephemeral&&d.bytes<=SIZE_MAX&&d.bytes<=stats.resident_bytes-total,"sealed bounded storage only");
        auto [it,ok]=blocks.try_emplace(d.version);need(ok,"data identity");
        auto& b=it->second;b.bytes.resize(size_t(d.bytes));total+=d.bytes;b.sealed=d.sealed_ephemeral;
        b.initial=!d.initial_locations.empty();
    }
    need(total==stats.resident_bytes,"exact resident reservation");
    std::set<DataVersion> copied;
    for(auto& in:inputs){
        auto& b=blocks.at(in.version);
        need(b.initial&&copied.insert(in.version).second&&in.bytes.size()==b.bytes.size(),"initial input identity");
        std::copy(in.bytes.begin(),in.bytes.end(),b.bytes.begin());stats.copied_input_bytes+=in.bytes.size();
    }
    for(auto& [id,b]:blocks)if(b.initial)need(copied.contains(id),"missing initial input");
    CreditLedger ledger(caps);
    std::vector<Node> nodes;nodes.reserve(plan.steps.size());
    std::vector<size_t> degree(plan.steps.size());
    std::vector<std::vector<size_t>> users(plan.steps.size());
    std::set<size_t> ready_compute,ready_commit,active;
    for(size_t i=0;i<plan.steps.size();i++){
        auto& s=plan.steps[i];auto& q=tasks.at(s.task)->semantic;
        need(s.charge[Resource::cpu_lanes]==1&&s.charge[Resource::task_slots]==1&&
             s.charge[Resource::event_slots]==1&&s.charge.valid()&&
             (s.kind==StepKind::commit||s.kind==StepKind::compute),"unsupported step charge");
        for(size_t k=0;k<caps.v.size();k++)need(s.charge.v[k]<=caps.v[k],"step cannot fit transient envelope");
        nodes.push_back({ledger.operation(i+1),{},{},false});
        if(s.kind==StepKind::compute){
            need(registered.contains(s.implementation),"missing implementation");
            for(auto a:q.accesses)if(a.write){
                auto& b=blocks.at(a.data);need(!b.initial&&!b.lifetime,"single producer");
                b.lifetime=std::make_unique<VersionLifetime>(a.data,nodes.back().op);
            }
        }else need(bool(commit),"missing commit handler");
        for(auto p:s.predecessors){need(p<i,"plan ancestry");users[p].push_back(i);++degree[i];}
        if(!degree[i])(s.kind==StepKind::commit?ready_commit:ready_compute).insert(i);
    }
    for(auto& [id,b]:blocks)need(b.initial||bool(b.lifetime),"missing producer");
    // No map mutation after worker startup. Worker callbacks receive only
    // the declared subranges, output writes and immutable input reads.
    auto views=[&](std::span<const DataAccess> accesses,bool committing){
        std::vector<GraphAccess> result;result.reserve(accesses.size());
        for(auto a:accesses){
            auto& b=blocks.at(a.data);
            auto region=std::span(b.bytes).subspan(a.offset,a.bytes);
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
        for(auto u:users[i]){
            need(degree[u]>0,"dependency underflow");
            if(!--degree[u])(plan.steps[u].kind==StepKind::commit?ready_commit:ready_compute).insert(u);
        }
    };
    auto acquire=[&](size_t i){for(auto v:readers(i))blocks.at(v).lifetime->acquire(nodes[i].op);};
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
            while(!ready_commit.empty()){
                auto i=*ready_commit.begin();auto& s=plan.steps[i];auto& n=nodes[i];
                auto ticket=ledger.admit(s.charge,n.op);
                if(!ticket){++stats.credit_denials;break;}
                n.ticket=*ticket;acquire(i);
                auto v=views(tasks.at(s.task)->semantic.accesses,true);commit(s.task,v);
                Immediate event(n.op);auto proof=event.proof();need(bool(proof),"owner commit proof");
                ready_commit.erase(i);complete(i,*proof);progress=true;
            }
            for(auto it=ready_compute.begin();it!=ready_compute.end()&&provider.available();){
                auto i=*it;auto& s=plan.steps[i];auto& n=nodes[i];
                auto ticket=ledger.admit(s.charge,n.op);
                if(!ticket){++stats.credit_denials;++it;continue;}
                n.ticket=*ticket;acquire(i);auto t=Clock::now();
                n.event=provider.submit({s.implementation,n.op,tasks.at(s.task)->semantic.accesses,{}});
                stats.dispatch_ns+=ns(t);active.insert(i);stats.peak_live=std::max<uint64_t>(stats.peak_live,active.size());
                it=ready_compute.erase(it);progress=true;
            }
            if(!progress&&stats.proofs<plan.steps.size()){
                need(!active.empty(),"no actual progress with remaining tasks");
                ++stats.waits;provider.wait_completion(epoch);
            }
        }
        // No time-based publication or reuse. All declared consumers
        // including commit readers have actually completed at boundary.
        for(auto& x:plan.retirements){
            need(std::all_of(x.after.begin(),x.after.end(),[&](size_t i){return nodes.at(i).done;}),"retirement obligation");
            auto& b=blocks.at(x.version);
            if(b.lifetime){b.lifetime->seal();need(b.lifetime->can_retire(),"live reader");b.lifetime->retire();}
            ++stats.retired;
        }
        need(stats.retired==blocks.size()&&ledger.live()==0&&ledger.used()==Credits{},"terminal accounting");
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

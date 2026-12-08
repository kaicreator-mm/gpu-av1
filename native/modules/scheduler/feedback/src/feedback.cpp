#include "hetero/feedback.hpp"
#include <algorithm>
#include <chrono>
#include <cstring>
#include <limits>
#include <set>
#include <stdexcept>
namespace hetero {
namespace {
using Clock=std::chrono::steady_clock;
uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
bool fits(const Credits& a,const Credits& b){for(size_t i=0;i<a.v.size();++i)if(a.v[i]>b.v[i])return false;return true;}
constexpr uint64_t min_cost=1000,max_cost=1000000000;
bool valid_cost(Cost c){return c.kind==CostKind::conservative&&c.ns>=min_cost&&c.ns<=max_cost;}
}
void FeedbackBook::seed(FeedbackKey key,Cost cost){
    need(key.operation&&key.implementation&&key.device&&key.items&&key.lanes&&valid_cost(cost),"feedback seed");
    need(rows_.contains(key)||rows_.size()<1024,"feedback key budget");
    auto [it,inserted]=rows_.try_emplace(key,Record{FeedbackEstimate{cost,0,0,0,version_},cost,{},{},0,0});
    need(inserted||it->second.seed.ns==cost.ns,"conflicting seed");
}
bool FeedbackBook::observe(FeedbackKey k,uint64_t elapsed){
    auto& r=rows_.at(k);
    // Sub-resolution/overlong measurement is not a usable sample.
    if(elapsed<min_cost||elapsed>max_cost){r.pending.clear();r.previous.clear();r.streak=0;r.direction=0;return false;}
    r.pending.push_back(elapsed);
    if(r.pending.size()<3)return false;
    std::sort(r.pending.begin(),r.pending.end());
    auto median=r.pending[1];
    auto old=r.estimate.cost.ns;
    int dir=median*100>old*115?1:median*100<old*85?-1:0;
    if(!dir){r.pending.clear();r.previous.clear();r.direction=0;r.streak=0;return false;}
    if(r.direction!=dir||!r.streak){
        r.direction=dir;r.streak=1;r.previous=std::move(r.pending);r.pending.clear();return false;
    }
    r.previous.insert(r.previous.end(),r.pending.begin(),r.pending.end());r.pending.clear();
    need(r.previous.size()==6,"confirmed sample count");
    std::sort(r.previous.begin(),r.previous.end());
    auto p50=(r.previous[2]+r.previous[3])/2,p90=r.previous[5];
    auto next=std::clamp(p50,std::max(min_cost,old-old/4),std::min(max_cost,old+old/4));
    r.previous.clear();r.streak=0;r.direction=0;
    if(next==old)return false;
    need(version_!=UINT64_MAX,"feedback generation");
    r.estimate={{next,CostKind::measured},6,p50,p90,++version_};return true;
}
Cost FeedbackBook::estimate(FeedbackKey key,Cost fallback)const{
    auto it=rows_.find(key);return it==rows_.end()?fallback:it->second.estimate.cost;
}
std::map<FeedbackKey,FeedbackEstimate> FeedbackBook::snapshot()const{
    std::map<FeedbackKey,FeedbackEstimate> out;for(auto& [k,v]:rows_)out.emplace(k,v.estimate);return out;
}
FeedbackStats execute_feedback_cpu(PlanRequest r,uint64_t control,std::span<const GraphInput> inputs,
                                  std::vector<GraphImplementation> impl,FeedbackResult result,AdmissionUpdate update){
    auto start=Clock::now();FeedbackStats s{};
    need(r.profile.snapshot&&r.profile.admitted.valid()&&!r.profile.gpu_admitted&&r.devices.size()==1&&
        r.devices[0].kind==DeviceKind::cpu&&r.storage.size()==1&&r.storage[0].location==Location::host&&
        r.devices[0].storage==r.storage[0].id&&r.links.empty()&&!r.limits.epoch_tasks&&
        r.tasks.size()&&r.tasks.size()<=128&&r.data.size()<=4096,"feedback CPU scope");
    auto cap=r.profile.admitted;unsigned lanes=r.devices[0].lanes,ceiling=lanes;
    need(lanes&&lanes<=64&&lanes==r.profile.cpu_ids.size()&&lanes==cap[Resource::cpu_lanes]&&
        !cap[Resource::pinned_bytes]&&!cap[Resource::device_bytes]&&!cap[Resource::scratch_bytes]&&control&&control<cap[Resource::host_bytes],"feedback admission");
    // Validate full semantic graph under the original admission first.
    s.trace.reserve(r.tasks.size());
    auto initial=generate_plan(r);need(initial.status==PlanStatus::ok,"invalid initial graph");
    struct Block {std::vector<std::byte> bytes;bool initial{},published{};std::unique_ptr<VersionLifetime> life;};
    std::map<DataVersion,Block> blocks;
    uint64_t total=0;
    for(auto& d:r.data){
        need(d.bytes&&d.bytes<=cap[Resource::host_bytes]-control-total,"resident capacity");total+=d.bytes;
        bool initial_data=!d.initial_locations.empty();
        need(!initial_data||(d.initial_locations.size()==1&&d.initial_locations.front()==r.storage[0].id),"input storage");
        need(blocks.emplace(d.version,Block{{},initial_data,false,{}}).second,"version identity");
    }
    need(total<=r.storage[0].bytes,"resident storage bound");
    for(auto& d:r.data)blocks.at(d.version).bytes.resize(d.bytes);
    s.resident_bytes=total;cap[Resource::host_bytes]-=control+total;
    std::set<DataVersion> supplied;
    for(auto& i:inputs){auto& b=blocks.at(i.version);
        need(b.initial&&i.bytes.size()==b.bytes.size()&&supplied.insert(i.version).second,"input identity");
        std::copy(i.bytes.begin(),i.bytes.end(),b.bytes.begin());b.published=true;
    }
    for(auto& [v,b]:blocks)need(!b.initial||b.published,"missing input");
    struct Node {
        const PlanTask* task{};
        enum State{future,active,done} state=future;
        std::optional<Operation> op;
        std::optional<Ticket> ticket;
        std::unique_ptr<CompletionEvent> event;
        FeedbackKey key{};
        uint64_t elapsed{};
        Id plan_generation{},cost_version{};
        std::vector<GraphAccess> views;
    };
    std::map<Id,Node> nodes;
    std::map<Id,GraphImplementation> handlers;
    for(auto& i:impl)need(i.id&&i.run&&handlers.emplace(i.id,std::move(i)).second,"implementation identity");
    FeedbackBook book;
    for(auto& t:r.tasks){
        need(!t.semantic.commit_domain&&t.semantic.accesses.size()<=128&&t.semantic.dependencies.size()<=128&&t.variants.size()<=8,"bounded task");
        Node n{};n.task=&t;unsigned writes=0;std::set<DataVersion> seen;
        for(auto a:t.semantic.accesses){
            auto& b=blocks.at(a.data);need(seen.insert(a.data).second&&a.offset==0&&a.bytes==b.bytes.size(),"whole version access");
            if(a.write){need(!b.initial,"immutable input");++writes;n.views.push_back({a.data,{},b.bytes});}
            else n.views.push_back({a.data,b.bytes,{}});
        }
        need(writes==1,"single output version");
        for(auto& v:t.variants){
            auto& c=v.capability;need(handlers.contains(c.implementation)&&c.kind==DeviceKind::cpu&&c.device==r.devices[0].id&&c.resources[Resource::cpu_lanes]==1&&valid_cost(v.cost),"CPU variant scope");
            // Bound the key set to the current physical profile's possible lane caps.
            for(unsigned l=1;l<=ceiling;++l)book.seed({c.operation,c.implementation,c.device,t.semantic.work_items,l},v.cost);
        }
        need(nodes.emplace(t.semantic.task,std::move(n)).second,"task identity");
    }
    CreditLedger ledger(cap);
    std::vector<CpuImplementation> callbacks;
    for(auto& [id,h]:handlers){
        callbacks.push_back({id,[&,id](int lane,std::span<const DataAccess>,std::span<const std::byte> payload){
            Id task;need(payload.size()==sizeof task,"payload");std::memcpy(&task,payload.data(),sizeof task);
            // Map structure is immutable after setup; each active worker
            // writes only its own node's elapsed and output buffer.
            auto& n=nodes.at(task);auto t=Clock::now();
            handlers.at(id).run(lane,n.views);n.elapsed=ns(t);
        }});
    }
    CpuProvider cpu(r.profile,{ceiling,sizeof(Id),128},std::move(callbacks));
    auto ready=[&](Node& n){
        for(auto d:n.task->semantic.dependencies)if(nodes.at(d.task).state!=Node::done)return false;
        for(auto a:n.task->semantic.accesses)if(!a.write&&!blocks.at(a.data).published)return false;
        return true;
    };
    try{
        while(s.computed<nodes.size()){
            auto epoch=cpu.completion_epoch();bool progress=false,completed=false;
            for(auto& [id,n]:nodes)if(n.state==Node::active){
                auto status=n.event->poll();need(status!=EventStatus::failed,"actual worker failure");
                if(status!=EventStatus::complete)continue;
                auto proof=n.event->proof();need(proof.has_value(),"actual proof");
                std::vector<GraphAccess> readonly;
                for(auto& a:n.views){
                    if(!a.write.empty())readonly.push_back({a.version,a.write,{}});
                    else readonly.push_back(a);
                }
                if(result)result(id,readonly);
                for(auto a:n.task->semantic.accesses){auto& b=blocks.at(a.data);
                    if(a.write){b.life->publish(*proof);b.life->commit();b.published=true;}
                    else if(b.life){b.life->release(*n.op,*proof);++s.reader_releases;}
                }
                ledger.complete(*n.ticket,*proof);n.event.reset();n.ticket.reset();n.state=Node::done;
                ++s.proofs;++s.computed;++s.implementation_runs[n.key.implementation];
                s.trace.push_back({id,n.key.implementation,n.plan_generation,n.cost_version,n.key.lanes,n.elapsed});
                if(book.observe(n.key,n.elapsed))++s.updates;
                completed=progress=true;
            }
            if(completed&&update){
                auto next=update(s.computed,lanes);need(next&&next<=ceiling,"effective admission increase beyond authority");
                if(next!=lanes){++s.cap_changes;s.live_at_change+=ledger.live();
                    // Existing active nodes retain the same op/ticket/version.
                    s.preserved+=ledger.live();lanes=next;}
            }
            Credits effective=cap;effective[Resource::cpu_lanes]=lanes;
            if(fits(ledger.used(),effective)&&ledger.used()[Resource::cpu_lanes]<lanes&&cpu.available()){
                auto remaining=effective;for(size_t i=0;i<remaining.v.size();++i)remaining.v[i]-=ledger.used().v[i];
                std::vector<PlanTask> tasks;std::vector<std::vector<Variant>> choices;
                std::vector<PlanData> data;std::set<DataVersion> included;Id location=r.storage[0].id;
                tasks.reserve(nodes.size());choices.reserve(nodes.size());
                for(auto& [id,n]:nodes)if(n.state==Node::future&&ready(n)){
                    auto t=*n.task;t.semantic.dependencies={};
                    auto& v=choices.emplace_back(t.variants.begin(),t.variants.end());
                    for(auto& x:v)x.cost=book.estimate({x.capability.operation,x.capability.implementation,x.capability.device,t.semantic.work_items,lanes},x.cost);
                    t.variants=v;tasks.push_back(t);
                    for(auto a:t.semantic.accesses)if(included.insert(a.data).second){
                        auto& b=blocks.at(a.data);data.push_back({a.data,b.bytes.size(),a.write?std::span<const Id>{}:std::span<const Id>(&location,1),true});
                    }
                }
                if(!tasks.empty()){
                    auto q=r;q.profile.admitted=remaining;q.tasks=tasks;q.data=data;
                    auto device=r.devices[0];device.lanes=uint32_t(remaining[Resource::cpu_lanes]);q.devices=std::span(&device,1);
                    // Fixed resident memory is already precharged. S02
                    // also accounts for the frontier replicas, conservatively.
                    auto t=Clock::now();auto plan=generate_plan(q);s.planning_ns+=ns(t);++s.replans;++s.plan_generation;
                    if(plan.status==PlanStatus::ok){
                        for(auto& step:plan.steps){
                            need(step.kind==StepKind::compute,"noncompute frontier");
                            auto& n=nodes.at(step.task);need(n.state==Node::future&&ready(n),"stale future");
                            auto left=effective;for(size_t i=0;i<left.v.size();++i)left.v[i]-=ledger.used().v[i];
                            if(!fits(step.charge,left)||!cpu.available())continue;
                            auto op=ledger.operation(step.task);
                            // S01 requires output lifetime construction before
                            // producer admission. Keep it local until admitted.
                            std::unique_ptr<VersionLifetime> pending;
                            for(auto a:n.task->semantic.accesses)if(a.write)pending=std::make_unique<VersionLifetime>(a.data,op);
                            auto ticket=ledger.admit(step.charge,op);if(!ticket)continue;
                            n.op=op;n.ticket=*ticket;n.state=Node::active;
                            n.plan_generation=s.plan_generation;n.cost_version=book.version();
                            n.key={n.task->semantic.operation,step.implementation,step.device,n.task->semantic.work_items,lanes};
                            for(auto a:n.task->semantic.accesses){auto& b=blocks.at(a.data);
                                if(a.write)b.life=std::move(pending);
                                else if(b.life)b.life->acquire(op);
                            }
                            Id id=step.task;n.event=cpu.submit({step.implementation,op,n.task->semantic.accesses,std::as_bytes(std::span(&id,1))});
                            s.peak_active=std::max<uint64_t>(s.peak_active,ledger.live());progress=true;
                        }
                    }else{need(plan.status==PlanStatus::no_legal_plan&&ledger.live(),"future planning failed");++s.deferred;}
                }
            }else if(ledger.live())++s.deferred;
            if(!progress&&s.computed<nodes.size()){
                need(ledger.live(),"no runnable future");cpu.wait_completion(epoch);
            }
        }
        for(auto& [v,b]:blocks)if(b.life){b.life->seal();need(b.life->can_retire(),"unfinished reader");b.life->retire();++s.retired;}
        s.terminal=ledger.used();need(s.terminal==Credits{}&&!ledger.live(),"terminal credits");
        s.provider=cpu.stats();s.cost_version=book.version();s.costs=book.snapshot();s.wall_ns=ns(start);return s;
    }catch(...){
        for(auto& [id,n]:nodes)if(n.event)n.event->quiesce();
        for(auto& [id,n]:nodes)if(n.ticket)ledger.quarantine(*n.ticket);
        for(auto& [v,b]:blocks)if(b.life)b.life->quarantine();
        throw;
    }
}
}

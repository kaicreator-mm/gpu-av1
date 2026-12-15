#include "hetero/mixed_frontier.hpp"
#include "hetero/device_plan.hpp"
#include <algorithm>
#include <chrono>
#include <list>
#include <deque>
#include <set>
#include <stdexcept>
#include <thread>
namespace hetero {
namespace {
using Clock=std::chrono::steady_clock;
uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
void need(bool b,const char* msg){if(!b)throw std::logic_error(msg);}
struct Live {
    const MixedWork* work;
    Operation producer,consumer;
    std::unique_ptr<VersionLifetime> life;
    std::optional<Ticket> ticket;
    std::unique_ptr<CompletionEvent> event;
    bool releasing{};
};

void peak_live(MixedStats& stats,const CreditLedger& ledger,const std::list<Live>& live){
    stats.peak_active=std::max<uint64_t>(stats.peak_active,live.size());
    for(size_t k=0;k<stats.peak.v.size();k++)stats.peak.v[k]=std::max(stats.peak.v[k],ledger.used().v[k]);
}
template<class Signal,class Finished>
bool poll_live(CreditLedger& ledger,std::list<Live>& live,MixedStats& stats,Signal signal,Finished finished,PerformanceMonitor* monitor,const MixedQueueOptions& options){
    bool progress=false;
            for(auto it=live.begin();it!=live.end();){
                auto& x=*it;++stats.polls;
                auto tick=monitor?hpm_clock(CLOCK_THREAD_CPUTIME_ID):0;auto state=x.event->poll();if(monitor)stats.poll_cpu_ns+=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-tick;need(state!=EventStatus::failed,"physical operation failure");
                if(state!=EventStatus::complete){++it;continue;}
                auto proof=x.event->proof();need(bool(proof),"missing actual proof");++stats.proofs;
                if(monitor)monitor->record(0,x.work->id,x.life&&!x.releasing?HpmKind::producer_proof:HpmKind::final_proof);
                if(x.life&&!x.releasing){
                    need(proof->matches(x.producer),"producer proof");
                    x.life->publish(*proof);x.life->commit();ledger.complete(*x.ticket,*proof);
                    x.event.reset();x.life->acquire(x.consumer);x.life->seal();
                    ledger.begin_release(*x.ticket,*x.life,x.consumer);
                    x.releasing=true;if(monitor)monitor->record(0,x.work->id,HpmKind::release_submit);tick=monitor?hpm_clock(CLOCK_THREAD_CPUTIME_ID):0;x.event=x.work->consume(x.consumer);if(monitor)stats.consume_cpu_ns+=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-tick;
                    need(bool(x.event),"missing release event");signal(x.work->id,MixedPhase::produced);peak_live(stats,ledger,live);++it;
                }else{
                    need(proof->matches(x.releasing?x.consumer:x.producer),"final result proof identity");
                    tick=monitor?hpm_clock(CLOCK_THREAD_CPUTIME_ID):0;if(x.work->finalize)x.work->finalize();if(monitor)stats.finalize_cpu_ns+=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-tick;
                    if(options.final_proof)options.final_proof(x.work->id,x.releasing?x.consumer:x.producer,*proof);
                    if(x.life){
                        need(proof->matches(x.consumer),"release proof");
                        x.life->release(x.consumer,*proof);
                        ledger.finish_release(*x.ticket,*proof,*x.life);++stats.retired;
                    }else {ledger.complete(*x.ticket,*proof);signal(x.work->id,MixedPhase::produced);}
                    if(monitor)monitor->record(0,x.work->id,HpmKind::finished);
                    signal(x.work->id,MixedPhase::finished);++stats.completed;finished(x.work->id);it=live.erase(it);
                }
                progress=true;
            }
    return progress;
}
bool envelope_fits(const Credits& caps,const Credits& used,const MixedWork& w){
    for(size_t k=0;k<caps.v.size();++k){
        auto charge=std::max(w.work.v[k],w.kept.v[k]+w.release.v[k]);
        if(charge&&(used.v[k]>caps.v[k]||charge>caps.v[k]-used.v[k]))return false;
    }
    return true;
}
struct AdmissionPolicy {
    Credits physical,allowed;
    const MixedQueueOptions& options;
    uint64_t last_proofs=UINT64_MAX;
    void refresh(MixedStats& stats,const CreditLedger& ledger){
        if(!options.future_caps||last_proofs==stats.proofs)return;
        last_proofs=stats.proofs;
        auto next=options.future_caps(stats.completed,ledger.used());
        if(!next)return;
        need(next->valid(),"invalid future cap");
        for(size_t k=0;k<physical.v.size();++k)need(next->v[k]<=physical.v[k],"future cap exceeds physical capacity");
        if(*next==allowed)return;
        allowed=*next;++stats.policy_updates;
        if(options.monitor)options.monitor->record(0,0,HpmKind::policy,allowed[Resource::cpu_lanes]);
        if(ledger.live())++stats.updates_with_live;
        for(size_t k=0;k<allowed.v.size();++k)if(ledger.used().v[k]>allowed.v[k]){++stats.policy_overcommitted;break;}
    }
    bool fits(const MixedWork& w,const CreditLedger& ledger,MixedStats& stats)const{
        if(options.future_caps&&!envelope_fits(allowed,ledger.used(),w)){++stats.denials;++stats.policy_denials;return false;}
        return true;
    }
};
bool admit_live(const MixedWork& w,CreditLedger& ledger,std::list<Live>& live,MixedStats& stats,
                bool precheck,const Credits& caps,const AdmissionPolicy& policy){
    ++stats.checks;
    if(!policy.fits(w,ledger,stats))return false;
    if(precheck&&!envelope_fits(caps,ledger.used(),w)){++stats.denials;++stats.credit_denials;return false;}
    if(!w.available()){++stats.denials;++stats.availability_denials;return false;}
    auto p=ledger.operation(2*w.id),c=ledger.operation(2*w.id+1);
    live.push_back({&w,p,c,{},{},{},false});auto& x=live.back();
    if(w.retained){
        x.life=std::make_unique<VersionLifetime>(*w.retained,p);
        x.ticket=ledger.admit_retained(w.work,w.kept,w.release,*x.life);
    }else x.ticket=ledger.admit(w.work,p);
    if(!x.ticket){live.pop_back();++stats.denials;++stats.credit_denials;return false;}
    if(policy.options.monitor)policy.options.monitor->record(0,w.id,HpmKind::submit,w.work[Resource::cpu_lanes]?1:w.retained?2:3);
    auto tick=policy.options.monitor?hpm_clock(CLOCK_THREAD_CPUTIME_ID):0;x.event=w.launch(p);if(policy.options.monitor)stats.launch_cpu_ns+=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-tick;need(bool(x.event),"missing launch event");
    ++stats.admitted;peak_live(stats,ledger,live);return true;
}
void quarantine_live(CreditLedger& ledger,std::list<Live>& live)noexcept{
    for(auto& x:live)if(x.event)x.event->quiesce();
    for(auto& x:live){if(x.ticket)ledger.quarantine(*x.ticket);if(x.life)x.life->quarantine();}
}
void wait_or_progress(bool progress,const MixedQueueOptions& queue,const std::list<Live>& live,
                      MixedStats& stats,Clock::time_point start,Clock::time_point iteration,
                      bool& had_idle,Clock::time_point& idle_since,uint64_t& idle_ema){
            if(!progress){
                need(!live.empty(),"no progress with pending frontier");
                auto t=Clock::now();
                // A bounded device-only short polling interval prevents
                // short kernel/DMA gaps from always paying OS sleep latency.
                // Once budget expires, sleep; no indefinite busy-spin.
                bool device=queue.device_spin_ns&&std::any_of(live.begin(),live.end(),[](const Live& x){return !x.work->work[Resource::cpu_lanes];});
                had_idle=true;
                uint64_t window=queue.adaptive_spin?std::clamp<uint64_t>(idle_ema/2,2000,queue.device_spin_ns):queue.device_spin_ns;
                stats.adaptive_window_ns=window;
                // Charge spin iterations to elapsed service wall. A last iteration
                // may overshoot the soft limit; never claim hard CPU utilization.
                bool within_budget=!queue.adaptive_spin||stats.spin_ns<ns(start)/1000*queue.spin_budget_permille;
                if(device&&ns(idle_since)<window&&!within_budget)++stats.spin_budget_denials;
                if(device&&ns(idle_since)<window&&within_budget){
                    stats.spin_ns+=ns(iteration);return;
                }
                ++stats.sleep_calls;
                if(queue.completion_signal){
                    if(queue.completion_signal->wait(queue.notification_timeout_ns))++stats.notified_waits;
                    else ++stats.timeout_waits;
                }else std::this_thread::sleep_for(std::chrono::microseconds(10));
                stats.wait_ns+=ns(t);
            }else{
                if(had_idle){
                    auto sample=std::min<uint64_t>(ns(idle_since),200000);
                    idle_ema=(7*idle_ema+sample)/8;
                    ++stats.idle_samples;stats.idle_ema_ns=idle_ema;
                }
                had_idle=false;idle_since=Clock::now();
            }
}
}
MixedStats execute_mixed_frontier(Credits caps,std::span<const MixedWork> work,bool serialized,MixedQueueOptions queue){
    need(caps.valid()&&!work.empty()&&work.size()<=4096&&!queue.park_resources&&!queue.prepared_cpu_to_device,"frontier capacity");
    std::set<Id> ids;std::set<DataVersion> versions;
    for(auto& w:work){
        need(w.id&&w.id<UINT64_MAX/2&&ids.insert(w.id).second&&w.available&&w.launch&&w.work.valid()&&
             w.work[Resource::task_slots]&&w.work[Resource::event_slots],"work descriptor");
        need(bool(w.retained)==bool(w.consume),"retained consumer identity");
        if(w.retained){
            auto v=*w.retained;
            need(v.session&&v.object&&v.version&&versions.insert(v).second&&w.kept.valid()&&w.release.valid()&&
                 w.release[Resource::task_slots]&&w.release[Resource::event_slots],"retained descriptor");
        }else need(w.kept==Credits{}&&w.release==Credits{},"ordinary retained credits");
        for(size_t k=0;k<caps.v.size();k++)
            need(w.work.v[k]<=caps.v[k]&&w.kept.v[k]<=w.work.v[k]&&w.release.v[k]<=caps.v[k]-w.kept.v[k],"release envelope");
    }
    need(queue.enabled||queue.edges.empty(),"queue edges without queue");
    need(queue.edges.size()<=65536,"edge budget");
    need(queue.device_spin_ns<=50000&&(!queue.wake_on_proof||queue.enabled)&&(!queue.device_spin_ns||queue.enabled),"queue wait policy");
    need(!queue.completion_signal||(queue.enabled&&queue.notification_timeout_ns&&queue.notification_timeout_ns<=1000000),"notification wait policy");
    std::map<Id,size_t> index;
    std::vector<std::array<std::vector<size_t>,3>> users(work.size());
    std::vector<size_t> degree(work.size());
    std::set<size_t> ready;
    if(queue.enabled){
        for(size_t i=0;i<work.size();++i)index.emplace(work[i].id,i);
        std::set<std::tuple<Id,Id,MixedPhase>> unique;
        for(auto e:queue.edges){
            need(index.contains(e.from)&&index.contains(e.to)&&e.from!=e.to&&size_t(e.phase)<3&&unique.emplace(e.from,e.to,e.phase).second,"queue edge identity");
            auto a=index.at(e.from),b=index.at(e.to);users[a][size_t(e.phase)].push_back(b);++degree[b];
        }
        // Reject cycles before any submission, even for phase edges.
        auto remaining=degree;std::vector<size_t> visit;
        for(size_t i=0;i<work.size();++i)if(!remaining[i]){visit.push_back(i);ready.insert(i);}
        for(size_t i=0;i<visit.size();++i)for(auto& group:users[visit[i]])for(auto v:group)if(!--remaining[v])visit.push_back(v);
        need(visit.size()==work.size(),"queue dependency cycle");
    }
    CreditLedger local(caps);auto& ledger=queue.external_ledger?*queue.external_ledger:local;
    need(ledger.capacity()==caps&&!ledger.live()&&ledger.used()==Credits{},"external frontier ledger not idle or capacity mismatch");std::list<Live> live;
    std::vector<bool> admitted(work.size());MixedStats stats;auto start=Clock::now();
    stats.dependency_edges=queue.edges.size();stats.ready_peak=ready.size();
    auto signal=[&](Id id,MixedPhase phase){
        if(!queue.enabled)return;
        for(auto v:users[index.at(id)][size_t(phase)]){
            need(degree[v]&&!admitted[v],"queue dependency underflow");
            if(!--degree[v])ready.insert(v);
        }
        stats.ready_peak=std::max<uint64_t>(stats.ready_peak,ready.size());
    };
    AdmissionPolicy policy{caps,caps,queue};
    need(!queue.adaptive_spin||(queue.enabled&&queue.device_spin_ns>=2000&&queue.spin_budget_permille>0&&queue.spin_budget_permille<=1000),"adaptive spin policy");
    bool retry=true,had_idle=false;auto idle_since=Clock::now();
    uint64_t idle_ema=queue.device_spin_ns;
    try{
        while(stats.completed<work.size()){
            auto iteration=Clock::now();bool progress=false;
            progress=poll_live(ledger,live,stats,signal,[](Id){},queue.monitor,queue);
            policy.refresh(stats,ledger);
            auto admit=[&](size_t i){
                auto& w=work[i];
                if(!admit_live(w,ledger,live,stats,queue.enabled,caps,policy))return false;
                admitted[i]=true;progress=true;signal(w.id,MixedPhase::submitted);return true;
            };
            if(queue.enabled){
                if(!queue.wake_on_proof||retry||progress){
                for(auto it=ready.begin();it!=ready.end()&&(!serialized||live.empty());){
                    auto i=*it;
                    if(admit(i))it=ready.erase(it);else ++it;
                }
                }else ++stats.parked_rounds;
                retry=progress;
            }else for(size_t i=0;i<work.size()&&(!serialized||live.empty());i++){
                if(!admitted[i])admit(i);
            }
            wait_or_progress(progress,queue,live,stats,start,iteration,had_idle,idle_since,idle_ema);
        }
        need(live.empty()&&!ledger.live()&&ledger.used()==Credits{},"terminal credits");
        stats.terminal=ledger.used();stats.wall_ns=ns(start);return stats;
    }catch(...){
        quarantine_live(ledger,live);
        throw;
    }
}
MixedStats execute_streaming_frontier(Credits caps,MixedGenerationSource source,bool serialized,MixedQueueOptions queue,size_t generations,size_t descriptors){
    need(!queue.external_ledger&&!queue.final_proof,"bounded frontier options only");
    need(caps.valid()&&bool(source)&&queue.enabled&&queue.edges.empty()&&generations>=2&&generations<=8&&descriptors&&descriptors<=4096,"streaming admission");
    need(queue.device_spin_ns<=50000&&(!queue.completion_signal||(queue.notification_timeout_ns&&queue.notification_timeout_ns<=1000000)),"streaming wait policy");
    need(!queue.adaptive_spin||(queue.device_spin_ns>=2000&&queue.spin_budget_permille>0&&queue.spin_budget_permille<=1000),"adaptive spin policy");
    struct Generation{MixedGeneration fragment;size_t remaining;};
    struct Node{const MixedWork* work;Generation* generation;size_t degree{};bool admitted{};unsigned phase{};std::array<std::vector<Id>,3> users;};
    std::list<Generation> active;
    std::map<Id,Node> nodes;
    std::deque<std::vector<Id>> history;
    std::set<Id> proved;
    // Ready order: descriptor order within a generation; DMA/CPU/GPU
    // priority remains a caller's choice, not encoded by task ID.
    using Priority=std::pair<uint64_t,Id>;
    std::set<Priority> ready;
    std::map<Id,uint64_t> priorities;
    std::map<Id,const MixedWork*> alternatives;
    using Deficit=std::pair<size_t,uint64_t>;
    std::array<std::set<std::pair<uint64_t,Priority>>,static_cast<size_t>(Resource::count)> blocked;
    std::map<Priority,std::vector<Deficit>> parked;
    uint64_t next_priority=0,high_id=0;
    bool eof=false;
    CreditLedger ledger(caps);std::list<Live> live;MixedStats stats;auto start=Clock::now();
    auto signal=[&](Id id,MixedPhase phase){
        auto& n=nodes.at(id);unsigned bit=1u<<size_t(phase);
        need(!(n.phase&bit),"streaming duplicate proof phase");n.phase|=bit;
        for(auto v:n.users[size_t(phase)]){
            auto& target=nodes.at(v);need(target.degree&&!target.admitted,"streaming dependency underflow");
            if(!--target.degree){ready.emplace(priorities.at(v),v);if(queue.monitor)queue.monitor->record(0,v,HpmKind::ready);}
        }
        n.users[size_t(phase)].clear();
        stats.ready_peak=std::max<uint64_t>(stats.ready_peak,ready.size());
    };
    auto inject=[&](){
        auto tick=queue.monitor?hpm_clock(CLOCK_THREAD_CPUTIME_ID):0;auto item=source();if(queue.monitor)stats.source_cpu_ns+=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-tick;if(!item){eof=true;return false;}
        auto& fragment=*item;
        need(!fragment.work.empty()&&fragment.work.size()<=descriptors-nodes.size()&&fragment.edges.size()<=65536,"streaming descriptor bound");
    std::set<Id> ids;std::set<DataVersion> versions;
    for(auto& w:fragment.work){
        need(w.id&&w.id<UINT64_MAX/2&&ids.insert(w.id).second&&w.available&&w.launch&&w.work.valid()&&
             w.work[Resource::task_slots]&&w.work[Resource::event_slots],"work descriptor");
        need(bool(w.retained)==bool(w.consume),"retained consumer identity");
        if(w.retained){
            auto v=*w.retained;
            need(v.session&&v.object==w.id&&v.version&&versions.insert(v).second&&w.kept.valid()&&w.release.valid()&&
                 w.release[Resource::task_slots]&&w.release[Resource::event_slots],"retained descriptor");
        }else need(w.kept==Credits{}&&w.release==Credits{},"ordinary retained credits");
        for(size_t k=0;k<caps.v.size();k++)
            need(w.work.v[k]<=caps.v[k]&&w.kept.v[k]<=w.work.v[k]&&w.release.v[k]<=caps.v[k]-w.kept.v[k],"release envelope");
    }

        need(fragment.alternatives.size()<=fragment.work.size(),"alternative bound");
        std::set<Id> alternate_ids;
        for(auto& w:fragment.alternatives){
            need(queue.prepared_cpu_to_device&&ids.contains(w.id)&&alternate_ids.insert(w.id).second,"alternative identity");
            auto primary=std::find_if(fragment.work.begin(),fragment.work.end(),[&](const MixedWork& a){return a.id==w.id;});
            need(primary!=fragment.work.end()&&!primary->retained&&primary->work[Resource::cpu_lanes]&&!w.work[Resource::cpu_lanes]&&w.retained&&w.available&&w.launch&&w.consume&&w.finalize,"alternative route contract");
            auto v=*w.retained;
            need(v.session&&v.object==w.id&&v.version&&w.work.valid()&&w.kept.valid()&&w.release.valid()&&w.work[Resource::task_slots]&&w.work[Resource::event_slots]&&w.release[Resource::task_slots]&&w.release[Resource::event_slots],"alternative descriptor");
            for(size_t k=0;k<caps.v.size();++k)need(w.work.v[k]<=caps.v[k]&&w.kept.v[k]<=w.work.v[k]&&w.release.v[k]<=caps.v[k]-w.kept.v[k],"alternative envelope");
        }
        for(auto& w:fragment.work)need(w.id>high_id,"streaming monotonic identity");
        std::map<Id,size_t> degree;
        std::map<Id,std::vector<Id>> successors;
        std::set<std::tuple<Id,Id,MixedPhase>> unique;
        for(auto id:ids)degree.emplace(id,0);
        for(auto e:fragment.edges){
            need(ids.contains(e.to)&&e.from!=e.to&&size_t(e.phase)<3&&unique.emplace(e.from,e.to,e.phase).second,"streaming edge identity");
            need(ids.contains(e.from)||nodes.contains(e.from)||proved.contains(e.from),"streaming unknown predecessor");
            if(ids.contains(e.from)){++degree.at(e.to);successors[e.from].push_back(e.to);}
        }
        std::vector<Id> visit;for(auto [id,d]:degree)if(!d)visit.push_back(id);
        for(size_t i=0;i<visit.size();i++)for(auto v:successors[visit[i]])if(!--degree.at(v))visit.push_back(v);
        need(visit.size()==ids.size(),"streaming dependency cycle");
        auto count=fragment.work.size();active.push_back({std::move(fragment),count});auto& generation=active.back();
        for(auto& w:generation.fragment.work){
            nodes.emplace(w.id,Node{&w,&generation,0,false,0,{}});priorities.emplace(w.id,next_priority++);
            if(queue.monitor)queue.monitor->record(0,w.id,HpmKind::inject);
        }
        for(auto& w:generation.fragment.alternatives)alternatives.emplace(w.id,&w);
        stats.alternative_peak=std::max<uint64_t>(stats.alternative_peak,alternatives.size());
        for(auto e:generation.fragment.edges){
            if(proved.contains(e.from))continue;
            auto& from=nodes.at(e.from);if(from.phase&(1u<<size_t(e.phase)))continue;
            from.users[size_t(e.phase)].push_back(e.to);++nodes.at(e.to).degree;
        }
        for(auto& w:generation.fragment.work)if(!nodes.at(w.id).degree){ready.emplace(priorities.at(w.id),w.id);if(queue.monitor)queue.monitor->record(0,w.id,HpmKind::ready);}
        stats.dependency_edges+=generation.fragment.edges.size();high_id=*ids.rbegin();++stats.injected_generations;
        if(!live.empty())++stats.live_injections;
        stats.descriptor_peak=std::max<uint64_t>(stats.descriptor_peak,nodes.size());stats.ready_peak=std::max<uint64_t>(stats.ready_peak,ready.size());
        return true;
    };
    auto retire=[&](){
        bool progress=false;
        while(!active.empty()&&!active.front().remaining){
            std::vector<Id> retired;
            for(auto& w:active.front().fragment.work){
                auto& n=nodes.at(w.id);need(n.phase==7&&n.admitted,"streaming retirement proof");
                need(n.users[0].empty()&&n.users[1].empty()&&n.users[2].empty(),"streaming outstanding edge");
                proved.insert(w.id);retired.push_back(w.id);nodes.erase(w.id);priorities.erase(w.id);alternatives.erase(w.id);
            }
            active.pop_front();history.push_back(std::move(retired));++stats.retired_generations;progress=true;
            if(history.size()>2){for(auto id:history.front())proved.erase(id);history.pop_front();}
            stats.history_peak=std::max<uint64_t>(stats.history_peak,proved.size());
        }
        return progress;
    };
    need(!queue.bounded_wake||(queue.park_resources&&!queue.future_caps),"bounded wake requires fixed admission");
    AdmissionPolicy policy{caps,caps,queue};
    auto headroom=[&](size_t k){auto cap=policy.allowed.v[k],used=ledger.used().v[k];return cap>used?cap-used:0;};
    auto deficit=[&](const MixedWork& w)->std::optional<Deficit>{
        for(size_t k=0;k<caps.v.size();++k){
            auto n=std::max(w.work.v[k],w.kept.v[k]+w.release.v[k]);
            if(n>headroom(k))return Deficit{k,n};
        }return {};
    };
    auto eligible=[&](Id id)->const MixedWork*{
        auto it=alternatives.find(id);
        if(it==alternatives.end()||policy.allowed[Resource::cpu_lanes]>=caps[Resource::cpu_lanes])return nullptr;
        auto& primary=*nodes.at(id).work;
        auto cpu=size_t(Resource::cpu_lanes);
        if(primary.work[Resource::cpu_lanes]<=headroom(cpu))return nullptr;
        return it->second;
    };
    auto park=[&](Priority key){
        if(!queue.park_resources)return false;
        auto d=deficit(*nodes.at(key.second).work);
        if(!d)return false;
        std::vector<Deficit> needs{*d};
        if(auto alt=eligible(key.second);alt&&(!queue.prefer_alternative||queue.prefer_alternative(key.second,policy.allowed,ledger.used()))){
            auto other=deficit(*alt);if(!other)return false;
            if(*other!=*d)needs.push_back(*other);
        }
        need(parked.emplace(key,needs).second,"duplicate park");
        for(auto [k,n]:needs)blocked[k].emplace(n,key);
        if(queue.monitor)queue.monitor->record(0,key.second,HpmKind::park,d->first);
        ++stats.resource_parks;stats.blocked_peak=std::max<uint64_t>(stats.blocked_peak,parked.size());return true;
    };
    auto unpark=[&](Priority key){
        auto it=parked.find(key);need(it!=parked.end(),"orphan blocked task");
        for(auto [j,n]:it->second)blocked[j].erase({n,key});
        parked.erase(it);ready.insert(key);++stats.resource_wakes;
        if(queue.monitor)queue.monitor->record(0,key.second,HpmKind::wake);
    };
    uint64_t last_policy_updates=0;
    auto wake=[&](){
        bool changed=false;
        // A policy transition may enable an alternative that was not
        // eligible when this task was parked. Reconsider only these tasks.
        if(last_policy_updates!=stats.policy_updates){
            last_policy_updates=stats.policy_updates;
            std::vector<Priority> reconsider;
            for(auto& [key,needs]:parked){(void)needs;if(alternatives.contains(key.second))reconsider.push_back(key);}
            for(auto key:reconsider){unpark(key);changed=true;}
        }
        for(size_t k=0;k<blocked.size();++k){
            // The old wake loop uses unchanged ledger headroom until the
            // next admission pass. Under a deep ready backlog this wakes
            // every waiter for a single returned credit. Bound speculative
            // wakes by that credit and reindex genuinely blocked tasks.
            auto budget=headroom(k);
            while(!blocked[k].empty()&&blocked[k].begin()->first<=(queue.bounded_wake?budget:headroom(k))){
                auto [charge,key]=*blocked[k].begin();
                if(queue.bounded_wake){
                    auto d=deficit(*nodes.at(key.second).work);
                    if(d){
                        need(d->first!=k,"wake deficit identity");
                        auto& needs=parked.at(key);need(needs.size()==1,"fixed route wake");
                        blocked[k].erase({charge,key});needs[0]=*d;
                        blocked[d->first].emplace(d->second,key);
                        continue;
                    }
                    budget-=charge;
                }
                unpark(key);changed=true;
            }
        }
        return changed;
    };
    bool retry=true,had_idle=false;auto idle_since=Clock::now();uint64_t idle_ema=queue.device_spin_ns;
    try{
        while(!eof||!active.empty()){
            auto iteration=Clock::now();bool progress=false;
            progress=poll_live(ledger,live,stats,signal,[&](Id id){--nodes.at(id).generation->remaining;},queue.monitor,queue);
            policy.refresh(stats,ledger);
            if(retire())progress=true;
            while(!eof&&active.size()<generations){
                if(!inject())break;
                progress=true;
            }
            if(eof&&active.empty())break;
            if(queue.park_resources&&wake())progress=true;
            auto admit=[&](Id id){
                auto& node=nodes.at(id);auto& w=*node.work;
                if(auto alt=eligible(id)){
                    bool preferred=!queue.prefer_alternative||queue.prefer_alternative(id,policy.allowed,ledger.used());
                    if(!preferred)++stats.cost_vetoes;
                    if(preferred&&admit_live(*alt,ledger,live,stats,true,caps,policy)){
                        ++stats.route_changes;node.admitted=true;progress=true;signal(id,MixedPhase::submitted);return true;
                    }
                }
                if(!admit_live(w,ledger,live,stats,true,caps,policy))return false;
                node.admitted=true;progress=true;signal(w.id,MixedPhase::submitted);return true;
            };
            if(!queue.wake_on_proof||retry||progress){
                for(auto it=ready.begin();it!=ready.end()&&(!serialized||live.empty());){
                    auto key=*it;auto id=key.second;
                    if(admit(id)||park(key))it=ready.erase(it);else ++it;
                }
            }else ++stats.parked_rounds;
            retry=progress;
            wait_or_progress(progress,queue,live,stats,start,iteration,had_idle,idle_since,idle_ema);
        }
        need(stats.injected_generations&&stats.injected_generations==stats.retired_generations&&nodes.empty()&&alternatives.empty()&&parked.empty()&&ready.empty()&&live.empty()&&!ledger.live()&&ledger.used()==Credits{},"streaming terminal credits");
        stats.terminal=ledger.used();stats.wall_ns=ns(start);return stats;
    }catch(...){
        quarantine_live(ledger,live);
        throw;
    }
}
PlannedFrontierStats execute_planned_frontier(const PlanRequest& req,MixedResolver resolve,bool serialized,PlannedFrontierOptions options){
    need(bool(resolve)&&!req.limits.epoch_tasks&&(req.links.empty()||options.explicit_transfers)&&bool(options.cpu_epoch)==bool(options.wait_cpu),"composite frontier profile");
    for(auto& t:req.tasks){
        need(!t.semantic.commit_domain,"composite commit unsupported");
        for(auto d:t.semantic.dependencies)need(d.kind!=DependencyKind::committed,"composite commit dependency unsupported");
        for(auto a:t.semantic.accesses)need(!a.write,"composite output must be consumed inside capability");
    }
    for(auto& d:req.data)need(!d.initial_locations.empty()&&d.sealed_ephemeral,"composite immutable resident input");
    PlannedFrontierStats out;
    struct Adapter final:DevicePlanBackend {
        MixedResolver& resolve;
        PlannedFrontierOptions& options;
        PlannedFrontierStats& out;
        std::map<Id,PlanDevice> devices;
        using Key=std::tuple<Id,Id,Id>;
        std::map<Key,MixedWork> work;
        std::map<Id,size_t> index;
        static Key key(const PlanStep& s){return {s.task,s.device,s.implementation};}
        Adapter(MixedResolver& r,PlannedFrontierOptions& o,PlannedFrontierStats& s):resolve(r),options(o),out(s){}
        DeviceWork bind(const PlanStep& s){
            need(s.kind==StepKind::compute||(options.explicit_transfers&&s.kind==StepKind::transfer),"unsupported composite step");
            auto kind=devices.at(s.device).kind;
            need((s.kind==StepKind::compute&&(kind==DeviceKind::cpu||kind==DeviceKind::cuda))||(s.kind==StepKind::transfer&&kind==DeviceKind::dma),"composite device");
            auto w=resolve(s);
            need(w.id==s.task&&w.available&&w.launch&&bool(w.retained)==bool(w.consume),"resolved task identity");
            if(kind!=DeviceKind::cpu)need(bool(options.abort_provider),"device composite requires explicit abort authority");
            if(s.kind==StepKind::transfer)need(!w.retained,"transfer retention unsupported");
            DeviceWork d{w.work,w.kept,w.release,w.retained};
            need(work.emplace(key(s),std::move(w)).second,"duplicate composite task");
            return d;
        }
        DeviceWork describe(const PlanStep& s)override{
            if(s.kind==StepKind::compute){index.emplace(s.task,out.route.size());out.route.push_back(s.device);}return bind(s);
        }
        std::optional<DeviceWork> describe_alternative(const PlanStep&,const PlanStep& s)override{
            if(!options.prepared_alternatives)return {};
            return bind(s);
        }
        bool can_rebind(const PlanStep&,const PlanStep& s)const override{return options.prepared_alternatives&&work.contains(key(s));}
        // Immutable replicas are already owned/precharged by the caller;
        // actual slot backing and teardown remain provider authority.
        Credits prepare(const PlanRequest&,const ExecutionPlan& p)override{return p.resident;}
        bool available(const PlanStep& s)const override{return work.at(key(s)).available();}
        std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess>)override{
            if(s.kind==StepKind::compute){
                out.route.at(index.at(s.task))=s.device;
                if(devices.at(s.device).kind==DeviceKind::cpu)++out.cpu_tasks;else ++out.cuda_tasks;
            }
            return work.at(key(s)).launch(op);
        }
        std::unique_ptr<CompletionEvent> release(const PlanStep& s,const Operation& op)override{return work.at(key(s)).consume(op);}
        void finalize(const PlanStep& s)override{auto& w=work.at(key(s));if(w.finalize)w.finalize();}
        std::optional<uint64_t> cpu_epoch()const override{if(options.cpu_epoch)return options.cpu_epoch();return {};}
        void wait_cpu(uint64_t epoch)override{options.wait_cpu(epoch);}
        void retire(ReplicaKey)override{} // logical retirement; caller retains backing until teardown
        void finish()override{}
        bool abort()noexcept override{try{return !options.abort_provider||options.abort_provider();}catch(...){return false;}}
    } backend(resolve,options,out);
    for(auto d:req.devices)backend.devices.emplace(d.id,d);
    auto s=execute_device_plan(req,0,backend,serialized,DeviceDispatch::queues,options.trace,DeviceExecution::epoch_barrier,std::move(options.observe),std::move(options.select));
    out.planning_ns=s.planning_ns;out.estimated_ns=s.estimated_ns;out.resident=s.resident;out.dependency_edges=s.dependency_edges;out.cpu_waits=s.cpu_waits;
    out.transfers=s.transfers;out.h2d=s.h2d;out.d2h=s.d2h;out.d2d=s.d2d;
    out.prepared_alternatives=s.prepared_alternatives;out.route_changes=s.route_changes;out.cross_storage_changes=s.cross_storage_changes;
    out.execution={s.computes,s.computes,s.proofs,s.retained,s.denials,s.event_polls,s.wait_ns,s.wall_ns,s.peak_active,s.peak,s.terminal};
    for(auto t:s.trace)out.trace.push_back({t.task,t.device,t.implementation,t.ready_ns,t.admit_ns,t.producer_proof_ns,t.release_submit_ns,t.final_proof_ns,t.done_ns});
    return out;
}
}

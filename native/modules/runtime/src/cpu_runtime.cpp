#include "hetero/cpu_runtime.hpp"
#include <algorithm>
#include <stdexcept>
namespace hetero {
namespace {void need(bool b,const char* m){if(!b)throw std::logic_error(m);}}
Credits CpuRuntime::job_budget(const ResourceProfile& p,CpuLimits l,uint64_t reserve){
    auto c=p.admitted;need(l.slots&&reserve<=c[Resource::host_bytes],"CPU runtime reservation");
    need(l.payload_bytes<=reserve/l.slots&&l.accesses<=reserve/l.slots/sizeof(DataAccess)&&
         l.payload_bytes<=reserve/l.slots-l.accesses*sizeof(DataAccess),"CPU runtime descriptor reservation");
    c[Resource::host_bytes]-=reserve;c[Resource::cpu_lanes]=0;
    c[Resource::pinned_bytes]=c[Resource::device_bytes]=c[Resource::scratch_bytes]=0;
    c[Resource::task_slots]=std::min<uint64_t>(c[Resource::task_slots],l.slots);
    c[Resource::event_slots]=std::min<uint64_t>(c[Resource::event_slots],l.slots);
    return c;
}
CpuRuntime::CpuRuntime(const ResourceProfile& p,CpuLimits l,uint64_t reserve,std::vector<CpuImplementation> h):
    ledger_(job_budget(p,l,reserve)),provider_(p,l,std::move(h)),limits_(l){}
void CpuRuntime::owner_only()const{need(std::this_thread::get_id()==owner_&&!committing_,"CPU runtime owner/reentry");}
CpuRuntime::~CpuRuntime(){
    // No user commits during destruction. Join all actual accesses.
    if(!poisoned_)quarantine_all();
}
bool CpuRuntime::submit(const CpuRequest& r){
    owner_only();need(!poisoned_&&r.task&&r.implementation&&bool(r.commit),"CPU runtime submission");
    need(!r.charge[Resource::cpu_lanes]&&!r.charge[Resource::pinned_bytes]&&!r.charge[Resource::device_bytes]&&
         r.charge[Resource::task_slots]==1&&r.charge[Resource::event_slots]==1,"CPU request charge");
    for(const auto& q:retained_)need(q.consumer.task()!=r.task&&q.producer.task()!=r.task,"reserved retained label");
    if(!provider_.available()){++stats_.pressure;return false;}
    auto commit=r.commit;auto op=ledger_.operation(r.task);auto ticket=ledger_.admit(r.charge,op);
    if(!ticket){++stats_.pressure;return false;}
    try{
        // Allocate owner record before publishing the actual worker job.
        pending_.push_back({op,*ticket,{},std::move(commit)});
        try{pending_.back().event=provider_.submit({r.implementation,op,r.accesses,r.payload});}
        catch(...){pending_.pop_back();throw;}
    }catch(...){ledger_.quarantine(*ticket);cancel();throw;}
    ++stats_.admitted;stats_.peak_live=std::max(stats_.peak_live,live());return true;
}
bool CpuRuntime::submit_retained(const CpuRetainedRequest& r){
    owner_only();need(!poisoned_&&r.task&&r.release_task&&r.task!=r.release_task&&r.implementation&&
        r.release_implementation&&r.select&&r.commit&&r.backing,"retained request");
    auto cpu_only=[](const Credits& c){return c.valid()&&!c[Resource::cpu_lanes]&&!c[Resource::pinned_bytes]&&!c[Resource::device_bytes]&&!c[Resource::scratch_bytes];};
    need(cpu_only(r.work)&&cpu_only(r.retained)&&cpu_only(r.release)&&
         r.work[Resource::task_slots]==1&&r.work[Resource::event_slots]==1&&
         r.release[Resource::task_slots]==1&&r.release[Resource::event_slots]==1,"retained credits");
    // This initial runtime supports one version and its final consumer.
    // The planner supplies any other immutable inputs as backing leases.
    need(r.producer_accesses.size()==1&&r.release_accesses.size()==1&&
         r.producer_accesses[0].write&&!r.release_accesses[0].write&&
         r.producer_accesses[0].data==r.output&&r.release_accesses[0].data==r.output&&
         r.producer_accesses[0].offset==0&&r.release_accesses[0].offset==0&&
         r.producer_accesses[0].bytes==r.release_accesses[0].bytes&&r.producer_accesses[0].bytes&&
         r.producer_payload.size()<=limits_.payload_bytes,"retained access identity");
    for(const auto& q:retained_)need(q.producer.task()!=r.task&&q.consumer.task()!=r.task&&
        q.producer.task()!=r.release_task&&q.consumer.task()!=r.release_task,"duplicate retained label");
    for(const auto& q:pending_)need(q.op.task()!=r.task&&q.op.task()!=r.release_task,"duplicate ordinary label");
    if(!provider_.available()){++stats_.pressure;return false;}
    auto producer=ledger_.operation(r.task),consumer=ledger_.operation(r.release_task);
    auto v=std::make_unique<VersionLifetime>(r.output,producer);
    // Copy all owned state before admitting or submitting the operation.
    retained_.push_back({std::move(v),producer,consumer,{}, {},r.release_implementation,
        {r.release_accesses.begin(),r.release_accesses.end()},r.select,r.commit,r.backing,false});
    auto& q=retained_.back();
    try{q.ticket=ledger_.admit_retained(r.work,r.retained,r.release,*q.version);}
    catch(...){retained_.pop_back();throw;}
    if(!q.ticket){retained_.pop_back();++stats_.pressure;return false;}
    try{q.event=provider_.submit({r.implementation,producer,r.producer_accesses,r.producer_payload});}
    catch(...){cancel();throw;}
    ++stats_.admitted;++stats_.retained_admitted;stats_.peak_live=std::max(stats_.peak_live,live());return true;
}
bool CpuRuntime::progress_ready(){
    // Service an actually completed retained producer/release without
    // waiting behind an unrelated ordinary ordered commit head.
    for(auto it=retained_.begin();it!=retained_.end();++it){
        auto& q=*it;auto status=q.event->poll();if(status==EventStatus::pending)continue;
        auto proof=q.event->proof();need(status==EventStatus::complete&&proof,"retained task failed");
        if(!q.releasing){
            need(proof->matches(q.producer),"retained producer identity");
            ledger_.complete(*q.ticket,*proof);q.version->publish(*proof);++stats_.retained_published;
            committing_=true;auto payload=q.select();committing_=false;
            need(payload.size()<=limits_.payload_bytes,"release payload size");
            q.version->acquire(q.consumer);q.version->seal();
            ledger_.begin_release(*q.ticket,*q.version,q.consumer);
            // Reserved logical slot guarantees a physical submission slot:
            // each admitted chain occupies at most one actual event.
            need(provider_.available(),"reserved physical release slot");
            auto event=provider_.submit({q.implementation,q.consumer,q.release_accesses,payload});
            q.event=std::move(event);q.releasing=true;return true;
        }
        need(proof->matches(q.consumer),"retained release identity");
        q.version->release(q.consumer,*proof);
        committing_=true;q.commit();committing_=false;
        q.version->commit();ledger_.finish_release(*q.ticket,*proof,*q.version);
        retained_.erase(it);++stats_.committed;++stats_.retained_released;return true;
    }
    if(pending_.empty())return false;
    auto& p=pending_.front();
    auto status=p.event->poll();if(status==EventStatus::pending)return false;
    auto proof=p.event->proof();need(status==EventStatus::complete&&proof&&proof->matches(p.op),"CPU task failed");
    committing_=true;p.commit();committing_=false;
    ledger_.complete(p.ticket,*proof);pending_.pop_front();++stats_.committed;return true;
}
bool CpuRuntime::progress(bool wait){
    owner_only();need(!poisoned_,"CPU runtime poisoned");
    try{
        while(live()){
            auto epoch=provider_.completion_epoch();
            if(progress_ready())return true;
            if(!wait)return false;
            provider_.wait_completion(epoch);
        }
        return false;
    }catch(...){committing_=false;cancel();throw;}
}
void CpuRuntime::drain(){owner_only();need(!poisoned_,"CPU runtime poisoned");while(live())progress(true);}
void CpuRuntime::quarantine_all(){
    for(auto& p:pending_){p.event->quiesce();ledger_.quarantine(p.ticket);}
    pending_.clear();
    // Keep quarantined version owners and backing until runtime teardown.
    for(auto& q:retained_){if(q.event)q.event->quiesce();if(q.ticket)ledger_.quarantine(*q.ticket);}
}
void CpuRuntime::cancel(){owner_only();if(!poisoned_){poisoned_=true;quarantine_all();}}
}

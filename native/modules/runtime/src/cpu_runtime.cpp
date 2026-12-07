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
    ledger_(job_budget(p,l,reserve)),provider_(p,l,std::move(h)){}
void CpuRuntime::owner_only()const{need(std::this_thread::get_id()==owner_&&!committing_,"CPU runtime owner/reentry");}
CpuRuntime::~CpuRuntime(){
    // Destruction never executes user commits; quiesce before releasing
    // any event/descriptor. Caller must keep external backing data live.
    if(!pending_.empty()){for(auto& p:pending_){p.event->quiesce();ledger_.quarantine(p.ticket);}pending_.clear();}
}
bool CpuRuntime::submit(const CpuRequest& r){
    owner_only();need(!poisoned_&&r.task&&r.implementation&&bool(r.commit),"CPU runtime submission");
    need(!r.charge[Resource::cpu_lanes]&&!r.charge[Resource::pinned_bytes]&&!r.charge[Resource::device_bytes]&&
         r.charge[Resource::task_slots]==1&&r.charge[Resource::event_slots]==1,"CPU request charge");
    if(!provider_.available()){++stats_.pressure;return false;}
    auto commit=r.commit;auto op=ledger_.operation(r.task);auto ticket=ledger_.admit(r.charge,op);
    if(!ticket){++stats_.pressure;return false;}
    try{
        // Allocate owner record before publishing the actual worker job.
        pending_.push_back({op,*ticket,{},std::move(commit)});
        try{pending_.back().event=provider_.submit({r.implementation,op,r.accesses,r.payload});}
        catch(...){pending_.pop_back();throw;}
    }catch(...){ledger_.quarantine(*ticket);cancel();throw;}
    ++stats_.admitted;stats_.peak_live=std::max(stats_.peak_live,pending_.size());return true;
}
bool CpuRuntime::progress(bool wait){
    owner_only();need(!poisoned_,"CPU runtime poisoned");if(pending_.empty())return false;
    auto& p=pending_.front();
    try{
        if(wait)need(p.event->quiesce(),"CPU quiescence");
        auto status=p.event->poll();if(status==EventStatus::pending)return false;
        auto proof=p.event->proof();need(status==EventStatus::complete&&proof&&proof->matches(p.op),"CPU task failed");
        committing_=true;p.commit();committing_=false;
        ledger_.complete(p.ticket,*proof);pending_.pop_front();++stats_.committed;return true;
    }catch(...){committing_=false;cancel();throw;}
}
void CpuRuntime::drain(){owner_only();while(!pending_.empty())progress(true);}
void CpuRuntime::cancel(){
    owner_only();poisoned_=true;
    for(auto& p:pending_){p.event->quiesce();ledger_.quarantine(p.ticket);}
    pending_.clear();
}
}

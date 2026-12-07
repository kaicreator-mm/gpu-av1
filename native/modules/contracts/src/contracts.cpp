#include "hetero/contracts.hpp"
#include <limits>
#include <algorithm>
#include <stdexcept>
namespace hetero {
namespace {
void require(bool value,const char* reason){if(!value)throw std::logic_error(reason);}
bool valid_id(DataVersion v){return v.session&&v.object&&v.version;}
}
bool Credits::valid()const noexcept{
    return (*this)[Resource::pinned_bytes]<=(*this)[Resource::host_bytes]
        &&(*this)[Resource::scratch_bytes]<=(*this)[Resource::device_bytes];
}
bool valid_task(const SemanticTask& t)noexcept{
    if(!t.task||!t.operation||!t.work_items)return false;
    for(auto d:t.dependencies)if(!d.task||d.task==t.task)return false;
    for(auto a:t.accesses)if(!valid_id(a.data)||!a.bytes||a.offset>std::numeric_limits<uint64_t>::max()-a.bytes)return false;
    return true;
}
bool eligible(const SemanticTask& t,const Capability& c,const Credits& cap)noexcept{
    if(!valid_task(t)||t.operation!=c.operation||!c.implementation||!c.equivalence||!c.device
       ||!c.min_items||c.min_items>c.max_items||t.work_items<c.min_items||t.work_items>c.max_items
       ||!c.resources.valid()||!cap.valid())return false;
    for(size_t i=0;i<cap.v.size();++i)if(c.resources.v[i]>cap.v[i])return false;
    return true;
}
CompletionEvent::CompletionEvent(Id task):task_(task){require(task,"invalid completion task");}
std::optional<CompletionProof> CompletionEvent::proof(){
    if(poll()==EventStatus::complete)return CompletionProof(task_);
    return {};
}
VersionLifetime::VersionLifetime(DataVersion id,Id producer):id_(id),producer_(producer){
    require(valid_id(id)&&producer,"invalid data version");
}
void VersionLifetime::publish(const CompletionProof& event){require(event.task()==producer_&&!published_&&!sealed_&&!retired_&&!quarantined_,"invalid publication");published_=true;}
void VersionLifetime::acquire(Id consumer){
    require(consumer&&published_&&!sealed_&&!retired_&&!quarantined_,"invalid acquisition");
    require(readers_.emplace(consumer,false).second,"duplicate reader");
}
void VersionLifetime::release(Id consumer,const CompletionProof& event){
    auto it=readers_.find(consumer);
    require(event.task()==consumer&&!retired_&&!quarantined_&&it!=readers_.end()&&!it->second,"invalid reader completion");
    it->second=true;
}
void VersionLifetime::seal(){require(published_&&!sealed_&&!retired_&&!quarantined_,"invalid expansion seal");sealed_=true;}
void VersionLifetime::commit(){require(published_&&!committed_&&!retired_&&!quarantined_,"invalid semantic commit");committed_=true;}
bool VersionLifetime::can_retire()const noexcept{
    if(!published_||!sealed_||!committed_||retired_||quarantined_)return false;
    for(const auto& [id,done]:readers_){(void)id;if(!done)return false;}
    return true;
}
void VersionLifetime::retire(){require(can_retire(),"version not retireable");retired_=true;}
CreditLedger::CreditLedger(Credits caps):caps_(caps){require(caps.valid(),"invalid capacity");}
std::optional<Id> CreditLedger::reserve(Credits work,Credits retained,Credits release,VersionLifetime* owner,Id producer){
    auto output=owner?std::optional<DataVersion>(owner->id()):std::nullopt;
    require(producer&&work.valid()&&retained.valid()&&release.valid(),"invalid credits");
    require(work[Resource::task_slots]&&work[Resource::event_slots],"missing work credits");
    if(output){
        require(valid_id(*output)&&!owner->published_&&!owner->retired_&&!owner->quarantined_&&release[Resource::task_slots]&&release[Resource::event_slots],"missing release credits");
        for(const auto& [id,e]:entries_){(void)id;require(e.output!=output,"duplicate retained version");}
    }
    for(const auto& [id,e]:entries_){(void)id;require(e.producer!=producer&&e.release_task!=producer,"duplicate live task");}
    Credits charge{},post{};
    for(size_t i=0;i<charge.v.size();++i){
        require(retained.v[i]<=work.v[i],"retained footprint exceeds producer");
        if(release.v[i]>std::numeric_limits<uint64_t>::max()-retained.v[i])return {};
        post.v[i]=retained.v[i]+release.v[i];
        // The provider must certify that transient producer resources
        // are no longer live before completion. Retained payload and
        // release operation may coexist; producer and release may not.
        charge.v[i]=std::max(work.v[i],post.v[i]);
        if(charge.v[i]>caps_.v[i]-used_.v[i])return {};
    }
    require(next_!=std::numeric_limits<Id>::max(),"ticket exhaustion");
    Id id=next_;
    // Allocate record before committing counters. Allocation failure leaves
    // both next ticket and all capacity unchanged.
    entries_.emplace(id,Entry{charge,post,output,owner,producer,0,State::running});
    for(size_t i=0;i<charge.v.size();++i)used_.v[i]+=charge.v[i];
    ++next_;return id;
}
std::optional<Id> CreditLedger::admit(Credits w,Id producer){return reserve(w,{},{},nullptr,producer);}
std::optional<Id> CreditLedger::admit_retained(Credits w,Credits kept,Credits r,VersionLifetime& v){return reserve(w,kept,r,&v,v.producer_);}
CreditLedger::Entry& CreditLedger::get(Id id){auto it=entries_.find(id);require(it!=entries_.end(),"stale ticket");return it->second;}
void CreditLedger::erase(Id id){
    auto charge=get(id).charged;
    for(size_t i=0;i<charge.v.size();++i)used_.v[i]-=charge.v[i];
    entries_.erase(id);
}
void CreditLedger::complete(Id id,const CompletionProof& event){
    auto& e=get(id);require(event.task()==e.producer&&e.state==State::running,"invalid producer completion");
    if(e.output){
        for(size_t i=0;i<used_.v.size();++i)used_.v[i]-=e.charged.v[i]-e.post_completion.v[i];
        e.charged=e.post_completion;e.state=State::retained;
    }else erase(id);
}
void CreditLedger::begin_release(Id id,const VersionLifetime& v,Id release_task){
    auto& e=get(id);require(e.state==State::retained&&e.owner==&v&&e.output==v.id()&&v.available()&&release_task,"wrong release owner");
    for(const auto& [other,q]:entries_){(void)other;require(q.producer!=release_task&&q.release_task!=release_task,"duplicate release task");}
    e.release_task=release_task;
    e.state=State::releasing;
}
void CreditLedger::finish_release(Id id,const CompletionProof& event,VersionLifetime& v){
    auto& e=get(id);require(event.task()==e.release_task&&e.state==State::releasing&&e.owner==&v&&e.output==v.id()&&v.can_retire(),"unsafe release");
    v.retire();erase(id);
}
void CreditLedger::quarantine(Id id){auto& e=get(id);e.state=State::quarantined;if(e.owner)e.owner->quarantine();}
}

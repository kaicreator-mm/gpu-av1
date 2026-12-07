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
CompletionEvent::CompletionEvent(const Operation& op):op_(op){
    require(op.state_->admitted.load(),"unadmitted completion operation");
    bool unused=false;
    require(op.state_->event_bound.compare_exchange_strong(unused,true),"operation event already bound");
}
std::optional<CompletionProof> CompletionEvent::proof(){
    if(poll()==EventStatus::complete)return CompletionProof(op_);
    return {};
}
VersionLifetime::VersionLifetime(DataVersion id,const Operation& producer):id_(id),producer_(producer){
    require(valid_id(id)&&!producer.state_->admitted.load(),"version must precede producer admission");
}
void VersionLifetime::publish(const CompletionProof& event){require(event.matches(producer_)&&!published_&&!sealed_&&!retired_&&!quarantined_,"invalid publication");published_=true;}
void VersionLifetime::acquire(const Operation& consumer){
    require(consumer.same_domain(producer_)&&!consumer.state_->event_bound.load()&&published_&&!sealed_&&!retired_&&!quarantined_,"invalid acquisition");
    require(readers_.emplace(consumer.task(),std::make_pair(consumer,false)).second,"duplicate reader");
}
void VersionLifetime::release(const Operation& consumer,const CompletionProof& event){
    auto it=readers_.find(consumer.task());
    require(event.matches(consumer)&&!retired_&&!quarantined_&&it!=readers_.end()&&it->second.first==consumer&&!it->second.second,"invalid reader completion");
    it->second.second=true;
}
void VersionLifetime::seal(){require(published_&&!sealed_&&!retired_&&!quarantined_,"invalid expansion seal");sealed_=true;}
void VersionLifetime::commit(){require(published_&&!committed_&&!retired_&&!quarantined_,"invalid semantic commit");committed_=true;}
bool VersionLifetime::can_retire()const noexcept{
    if(!published_||!sealed_||!committed_||retired_||quarantined_)return false;
    for(const auto& [id,done]:readers_){(void)id;if(!done.second)return false;}
    return true;
}
void VersionLifetime::retire(){require(can_retire(),"version not retireable");retired_=true;}
CreditLedger::CreditLedger(Credits caps):caps_(caps){require(caps.valid(),"invalid capacity");}
Operation CreditLedger::operation(Id task)const{
    require(task,"invalid operation label");return Operation(domain_,task);
}
std::optional<Ticket> CreditLedger::reserve(Credits work,Credits retained,Credits release,VersionLifetime* owner,const Operation& producer){
    auto output=owner?std::optional<DataVersion>(owner->id()):std::nullopt;
    require(producer.state_->domain==domain_&&!producer.state_->admitted.load()&&work.valid()&&retained.valid()&&release.valid(),"invalid credits");
    require(work[Resource::task_slots]&&work[Resource::event_slots],"missing work credits");
    if(output){
        require(valid_id(*output)&&!owner->published_&&!owner->retired_&&!owner->quarantined_&&release[Resource::task_slots]&&release[Resource::event_slots],"missing release credits");
        for(const auto& [id,e]:entries_){(void)id;require(e.output!=output,"duplicate retained version");}
    }
    for(const auto& [id,e]:entries_){(void)id;require(e.producer.task()!=producer.task()&&(!e.release_task||e.release_task->task()!=producer.task()),"duplicate live task");}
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
    entries_.emplace(id,Entry{charge,post,output,owner,producer,{},State::running});
    bool unused=false;
    if(!producer.state_->admitted.compare_exchange_strong(unused,true)){
        entries_.erase(id);throw std::logic_error("operation already admitted");
    }
    for(size_t i=0;i<charge.v.size();++i)used_.v[i]+=charge.v[i];
    ++next_;return Ticket(id,producer);
}
std::optional<Ticket> CreditLedger::admit(Credits w,const Operation& producer){return reserve(w,{},{},nullptr,producer);}
std::optional<Ticket> CreditLedger::admit_retained(Credits w,Credits kept,Credits r,VersionLifetime& v){return reserve(w,kept,r,&v,v.producer_);}
CreditLedger::Entry& CreditLedger::get(const Ticket& t){auto it=entries_.find(t.id_);require(it!=entries_.end()&&it->second.producer==t.op_,"stale or foreign ticket");return it->second;}
void CreditLedger::erase(const Ticket& id){
    auto charge=get(id).charged;
    for(size_t i=0;i<charge.v.size();++i)used_.v[i]-=charge.v[i];
    entries_.erase(id.id_);
}
void CreditLedger::complete(const Ticket& id,const CompletionProof& event){
    auto& e=get(id);require(event.matches(e.producer)&&e.state==State::running,"invalid producer completion");
    if(e.output){
        for(size_t i=0;i<used_.v.size();++i)used_.v[i]-=e.charged.v[i]-e.post_completion.v[i];
        e.charged=e.post_completion;e.state=State::retained;
    }else erase(id);
}
void CreditLedger::begin_release(const Ticket& id,const VersionLifetime& v,const Operation& release_task){
    auto& e=get(id);require(e.state==State::retained&&e.owner==&v&&e.output==v.id()&&v.available()&&release_task.state_->domain==domain_&&!release_task.state_->admitted.load(),"wrong release owner");
    for(const auto& [other,q]:entries_){(void)other;require(q.producer.task()!=release_task.task()&&(!q.release_task||q.release_task->task()!=release_task.task()),"duplicate release task");}
    bool unused=false;require(release_task.state_->admitted.compare_exchange_strong(unused,true),"release operation already admitted");
    e.release_task=release_task;
    e.state=State::releasing;
}
void CreditLedger::finish_release(const Ticket& id,const CompletionProof& event,VersionLifetime& v){
    auto& e=get(id);require(e.release_task&&event.matches(*e.release_task)&&e.state==State::releasing&&e.owner==&v&&e.output==v.id()&&v.can_retire(),"unsafe release");
    v.retire();erase(id);
}
void CreditLedger::quarantine(const Ticket& id){auto& e=get(id);e.state=State::quarantined;if(e.owner)e.owner->quarantine();}
}

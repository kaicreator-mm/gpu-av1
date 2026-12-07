#include "hetero/contracts.hpp"
#include <limits>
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
VersionLifetime::VersionLifetime(DataVersion id):id_(id){require(valid_id(id),"invalid data version");}
void VersionLifetime::publish(Id event){require(event&&!published_&&!sealed_&&!retired_&&!quarantined_,"invalid publication");published_=true;}
void VersionLifetime::acquire(Id consumer){
    require(consumer&&published_&&!sealed_&&!retired_&&!quarantined_,"invalid acquisition");
    require(readers_.emplace(consumer,false).second,"duplicate reader");
}
void VersionLifetime::release(Id consumer,Id event){
    auto it=readers_.find(consumer);
    require(event&&!retired_&&!quarantined_&&it!=readers_.end()&&!it->second,"invalid reader completion");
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
std::optional<Id> CreditLedger::reserve(Credits work,Credits release,const VersionLifetime* owner){
    auto output=owner?std::optional<DataVersion>(owner->id()):std::nullopt;
    require(work.valid()&&release.valid(),"invalid credits");
    require(work[Resource::task_slots]&&work[Resource::event_slots],"missing work credits");
    if(output){
        require(valid_id(*output)&&release[Resource::task_slots]&&release[Resource::event_slots],"missing release credits");
        for(const auto& [id,e]:entries_){(void)id;require(e.output!=output,"duplicate retained version");}
    }
    Credits charge{};
    for(size_t i=0;i<charge.v.size();++i){
        if(work.v[i]>caps_.v[i]-used_.v[i])return {};
        if(release.v[i]>caps_.v[i]-used_.v[i]-work.v[i])return {};
        charge.v[i]=work.v[i]+release.v[i];
    }
    require(next_!=std::numeric_limits<Id>::max(),"ticket exhaustion");
    Id id=next_;
    // Allocate record before committing counters. Allocation failure leaves
    // both next ticket and all capacity unchanged.
    entries_.emplace(id,Entry{charge,output,owner,State::running});
    for(size_t i=0;i<charge.v.size();++i)used_.v[i]+=charge.v[i];
    ++next_;return id;
}
std::optional<Id> CreditLedger::admit(Credits w){return reserve(w,{},{});}
std::optional<Id> CreditLedger::admit_retained(Credits w,Credits r,const VersionLifetime& v){return reserve(w,r,&v);}
CreditLedger::Entry& CreditLedger::get(Id id){auto it=entries_.find(id);require(it!=entries_.end(),"stale ticket");return it->second;}
void CreditLedger::erase(Id id){
    auto charge=get(id).charged;
    for(size_t i=0;i<charge.v.size();++i)used_.v[i]-=charge.v[i];
    entries_.erase(id);
}
void CreditLedger::complete(Id id,Id event){
    auto& e=get(id);require(event&&e.state==State::running,"invalid producer completion");
    if(e.output)e.state=State::retained;else erase(id);
}
void CreditLedger::begin_release(Id id,const VersionLifetime& v){
    auto& e=get(id);require(e.state==State::retained&&e.owner==&v&&v.available(),"wrong release owner");
    e.state=State::releasing;
}
void CreditLedger::finish_release(Id id,Id event,VersionLifetime& v){
    auto& e=get(id);require(event&&e.state==State::releasing&&e.owner==&v&&v.can_retire(),"unsafe release");
    v.retire();erase(id);
}
void CreditLedger::quarantine(Id id){get(id).state=State::quarantined;}
}

#include "gav1/core.hpp"
#include <algorithm>
#include <atomic>
#include <stdexcept>
#include <new>
namespace {
void need(bool ok,const char* msg){if(!ok)throw std::logic_error(msg);}
bool valid_task(const gav1::TaskId& t){
    return t.source.generation&&t.prediction.generation&&t.source.epoch==t.frame&&
        (t.reference==UINT64_MAX||(t.frame>0&&t.reference==t.frame-1))&&
        t.prediction.epoch==(t.reference==UINT64_MAX?t.frame:t.reference)&&
        (t.leaf_size==32||t.leaf_size==64)&&
        (t.tx_size==16||t.tx_size==32||t.tx_size==64)&&
        t.tx_size<=t.leaf_size/(t.plane?2:1)&&t.plane<3&&t.partition<=1&&t.zero<=1&&
        t.variant>0&&t.policy>0;
}

}
namespace gav1 {
namespace {
gav1_frame_view view(const FrameOwner& owner){
    gav1_frame_view v{};need(bool(owner)&&gav1_frame_get_view(owner.get(),&v)==GAV1_OK,"frame unavailable");return v;
}
bool same_profile(const gav1_frame_view& a,const gav1_frame_view& b){
    return a.visible_width==b.visible_width&&a.visible_height==b.visible_height&&a.padded_width==b.padded_width&&a.padded_height==b.padded_height;
}
}
void FramePair::begin(FrameOwner source){
    need(!source_&&next_!=UINT64_MAX,"active frame");
    auto v=view(source);
    need(v.epoch==next_&&(!reference_||(view(reference_).epoch+1==v.epoch&&same_profile(v,view(reference_)))),"source/reference epoch or profile");
    source_=std::move(source);retired_=false;
}
gav1_frame_view FramePair::source()const{need(!retired_,"retired reads");return view(source_);}
gav1_frame_view FramePair::reference()const{need(bool(source_)&&!retired_,"reference outside active reads");return view(reference_);}
void FramePair::retire_reads(){need(bool(source_)&&!retired_,"read retirement state");retired_=true;}
void FramePair::publish(FrameOwner reconstructed){
    need(bool(source_)&&retired_,"publish before read retirement");
    auto a=view(source_),b=view(reconstructed);
    need(a.epoch==b.epoch&&same_profile(a,b),"reconstruction identity");
    reference_=std::move(reconstructed);source_.reset();retired_=false;++next_;
}
void FramePair::reset(){need(!source_,"reset with active frame");reference_.reset();next_=0;retired_=false;}
CandidateArena::CandidateArena(size_t slots,size_t cap){
    need(slots>0&&slots<=UINT32_MAX&&slots<=cap/sizeof(Slot),"arena budget");
    static std::atomic<uint64_t> next{1};
    id_=next.fetch_add(1,std::memory_order_relaxed);need(id_!=0,"arena id exhausted");
    slots_.resize(slots);need(allocated_bytes()<=cap,"arena allocation cap");
}
CandidateArena::Slot& CandidateArena::at(CandidateHandle h){
    need(h.arena==id_&&h.slot<slots_.size(),"stale handle");
    auto& s=slots_[h.slot];need(s.state!=ResultState::empty&&s.generation==h.generation,"stale handle");return s;
}
unsigned CandidateArena::find(const Slot& s,const TaskId& c){
    for(unsigned i=0;i<s.count;i++)if(s.consumers[i]==c)return i;
    throw std::logic_error("unadmitted consumer");
}
CandidateHandle CandidateArena::reserve(const TaskId& t,std::span<const TaskId> consumers){
    need(valid_task(t)&&!consumers.empty()&&consumers.size()<=8,"task/consumer profile");
    // Consumers must describe the same immutable numeric operands, TX
    // size, Q and variant/policy; context location/ordinal may differ.
    for(size_t i=0;i<consumers.size();i++){
        const auto& c=consumers[i];
        need(valid_task(c)&&c.frame==t.frame&&c.reference==t.reference&&c.source==t.source&&c.prediction==t.prediction&&c.tx_size==t.tx_size&&c.qindex==t.qindex&&c.variant==t.variant&&c.policy==t.policy&&c.zero==t.zero,"consumer numeric identity");
        for(size_t j=0;j<i;j++)need(c!=consumers[j],"duplicate consumer");
    }
    for(auto& s:slots_)if(s.state!=ResultState::empty)need(s.producer!=t,"duplicate producer");
    for(uint32_t i=0;i<slots_.size();i++){
        auto& s=slots_[i];if(s.state!=ResultState::empty)continue;
        need(s.generation!=UINT64_MAX,"generation exhausted");++s.generation;
        s.producer=t;s.count=uint8_t(consumers.size());std::copy(consumers.begin(),consumers.end(),s.consumers.begin());
        s.pending=uint8_t((1u<<s.count)-1);s.active=s.finished=0;s.state=ResultState::reserved;++live_;
        return {i,s.generation,id_};
    }
    throw std::logic_error("arena backpressure");
}
void CandidateArena::finish() const{need(live_==0,"live arena");}
void CandidateArena::begin(CandidateHandle h){auto& s=at(h);need(s.state==ResultState::reserved,"producer state");s.state=ResultState::in_flight;}
void CandidateArena::publish(CandidateHandle h,const NumericResult& r){
    auto& s=at(h);unsigned n=s.producer.tx_size;std::array<int32_t,1024> dense{};
    need(s.state==ResultState::in_flight&&r.pixels==n*n&&r.sse<=uint64_t(n)*n*65025&&r.coeff.tx_size==n&&gav1_coeff_unpack(&r.coeff,dense.data(),std::min(n,32u)*std::min(n,32u))==GAV1_OK,"invalid completion");
    s.value=r;s.state=ResultState::ready;
}
const NumericResult& CandidateArena::acquire(CandidateHandle h,const TaskId& c){
    auto& s=at(h);unsigned bit=1u<<find(s,c);need(s.state==ResultState::ready&&(s.pending&bit),"unready/duplicate consumer");s.pending&=~bit;s.active|=bit;return s.value;
}
void CandidateArena::complete(CandidateHandle h,const TaskId& c){
    auto& s=at(h);unsigned bit=1u<<find(s,c);need(s.active&bit,"consumer not active");s.active&=~bit;s.finished|=bit;
}
void CandidateArena::release(CandidateHandle h){
    auto& s=at(h);need(s.state==ResultState::ready&&!s.pending&&!s.active&&s.finished==uint8_t((1u<<s.count)-1),"early release");s.state=ResultState::empty;--live_;
}
}

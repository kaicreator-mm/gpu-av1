#pragma once
// R9 C01: HME provider on R8 CUDA Driver/Completion/MixedWork.
// All handles and backing are EXTERNALLY admitted and owned by one context
// owner. No context creation, allocation, global scheduler or implicit fallback.
#include "segment_graph.hpp"
#include "me_contract.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <algorithm>
#include <cstring>
#include <limits>
#include <memory>
#include <thread>
namespace r9svt {
struct HmeArena {
 FrameBinding binding;
 uint64_t device;
};
struct HmeSlot {
 uint64_t descriptors,results;
 std::span<r9me::Search> pinned_desc;
 std::span<r9me::Result> pinned_result;
 void* stream;
 void* event;
};
enum class HmeRoute {native_cpu,small_gpu,large_gpu};
// No speculative GPU threshold. Caller must supply a measured break-even
// for its current residency/shape, or keep native CPU.
inline HmeRoute choose_hme(bool admitted,bool resident,bool slot_available,
 size_t count,size_t measured_min,bool small){
 if(!admitted||!resident||!slot_available||!measured_min||count<measured_min)return HmeRoute::native_cpu;
 return small?HmeRoute::small_gpu:HmeRoute::large_gpu;
}
template<class Driver=hetero::CudaDriver>
class HmeProvider:public std::enable_shared_from_this<HmeProvider<Driver>> {
 enum class State{idle,prepared,submitted,visible,failed};
 Driver& api_; HmeSlot slot_; void* small_;void* large_;
 const std::thread::id owner_=std::this_thread::get_id();
 State state_=State::idle;
 uint64_t generation_{};
 static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
 static void check(int rc,const char*m){if(rc)throw std::runtime_error(std::string(m)+":"+std::to_string(rc));}
 void owned()const{need(owner_==std::this_thread::get_id(),"HME context owner");}
 static bool extent(uint64_t base,uint64_t n){return base&&n&&n<=UINT64_MAX-base;}
 static bool separate(uint64_t a,uint64_t an,uint64_t b,uint64_t bn){return extent(a,an)&&extent(b,bn)&&(a+an<=b||b+bn<=a);}
public:
 // Context and physical slot lifetime remain with caller; must retain all
 // resources until idle or explicit successful drain, quarantine on failure.
 HmeProvider(Driver& api,HmeSlot slot,void* small,void* large,const hetero::ResourceProfile& profile):
  api_(api),slot_(slot),small_(small),large_(large){
  const auto& c=profile.admitted;
  need(profile.snapshot&&profile.gpu_admitted&&c.valid()&&small&&large&&slot.stream&&slot.event,"HME admission");
  need(!slot.pinned_desc.empty()&&slot.pinned_desc.size()<=4096&&slot.pinned_result.size()>=slot.pinned_desc.size(),"HME capacity");
  uint64_t a=slot.pinned_desc.size_bytes(),b=slot.pinned_result.size_bytes();
  need(a<=c[hetero::Resource::pinned_bytes]&&b<=c[hetero::Resource::pinned_bytes]-a&&
       a<=c[hetero::Resource::device_bytes]&&b<=c[hetero::Resource::device_bytes]-a,"HME slot budget");
  need(slot.descriptors%alignof(r9me::Search)==0&&slot.results%alignof(r9me::Result)==0&&separate(slot.descriptors,a,slot.results,b),"HME device slot alias/alignment");
  need(separate(reinterpret_cast<uintptr_t>(slot.pinned_desc.data()),a,reinterpret_cast<uintptr_t>(slot.pinned_result.data()),b),"HME host slot alias");
 }
 bool idle()const{owned();return state_==State::idle;}
 bool failed()const{owned();return state_==State::failed;}
 // A failed slot is never reused. This returns actual context drain status,
 // not an operation proof; owner must quarantine backing if false.
 bool drain_failed()noexcept{
  if(owner_!=std::this_thread::get_id()||state_!=State::failed)return false;
  try{return api_.ctx_sync()==0;}catch(...){return false;}
 }
 // Caller must keep native frame refs and backing leases until graph finalizes.
 // Source/ref may intentionally alias (read-only); writable slots cannot alias.
 hetero::MixedWork prepare(hetero::Id id,HmeArena src,HmeArena ref,std::span<const r9me::Search> jobs,HmeRoute route,
 std::function<void(std::span<const r9me::Result>)> consume){
  owned();need(state_==State::idle&&id&&consume&&!jobs.empty()&&jobs.size()<=slot_.pinned_desc.size(),"HME prepare state");
  need(route==HmeRoute::small_gpu||route==HmeRoute::large_gpu,"explicit GPU route required");
  auto valid_arena=[](const HmeArena& a){const auto&b=a.binding;return b.session&&b.object&&b.epoch&&b.storage&&b.slot&&a.device%4==0&&extent(a.device,b.bytes);};
  need(valid_arena(src)&&valid_arena(ref)&&src.binding.session==ref.binding.session,"HME arena identity");
  uint64_t a=slot_.pinned_desc.size_bytes(),b=slot_.pinned_result.size_bytes();
  for(auto v:{src,ref})need(separate(v.device,v.binding.bytes,slot_.descriptors,a)&&separate(v.device,v.binding.bytes,slot_.results,b),"HME writable overlap");
  for(auto& j:jobs)need(r9me::valid(j,src.binding.bytes,ref.binding.bytes)&&
     ((uint64_t(j.sw)*j.sh<=64)==(route==HmeRoute::small_gpu)),"HME descriptor/shape");
  need(generation_!=UINT64_MAX,"HME generation exhausted");
  auto self=this->shared_from_this();std::vector<r9me::Search> copy(jobs.begin(),jobs.end());
  const uint64_t gen=generation_+1;
  hetero::Credits charge{};charge[hetero::Resource::task_slots]=charge[hetero::Resource::event_slots]=1;
  auto work=hetero::MixedWork{id,charge,{},{},{},[self,gen]{self->owned();return self->generation_==gen&&self->state_==State::prepared;},
   [self,src,ref,copy=std::move(copy),route,gen](const hetero::Operation& op){
    self->owned();need(self->generation_==gen&&self->state_==State::prepared,"HME submit generation/state");
    auto launch=[self,src,ref,&copy,route]{
     self->state_=State::submitted;
     auto& s=self->slot_;auto& d=self->api_;
     std::copy(copy.begin(),copy.end(),s.pinned_desc.begin());
     check(d.h2d(s.descriptors,s.pinned_desc.data(),copy.size()*sizeof(r9me::Search),s.stream),"HME descriptor upload");
     uint64_t sp=src.device,rp=ref.device,dp=s.descriptors,op=s.results;unsigned n=static_cast<unsigned>(copy.size());
     void* args[]={&sp,&rp,&dp,&op,&n};
     check(d.launch(route==HmeRoute::small_gpu?self->small_:self->large_,route==HmeRoute::small_gpu?(n+7)/8:n,1,1,256,1,1,0,s.stream,args,nullptr),"HME kernel");
     check(d.d2h(s.pinned_result.data(),s.results,n*sizeof(r9me::Result),s.stream),"HME readback");
     check(d.record(s.event,s.stream),"HME record");
    };
    auto ready=[self,gen]{need(self->generation_==gen&&self->state_==State::submitted,"HME completion generation/state");int rc=self->api_.query(self->slot_.event);if(rc==600)return false;check(rc,"HME event");self->state_=State::visible;return true;};
    auto abort=[self,gen]{if(self->generation_!=gen)return false;self->state_=State::failed;return self->api_.ctx_sync()==0;};
    return std::make_unique<hetero::CudaCompletion>(op,launch,ready,abort);
   },{},[self,consume=std::move(consume),n=jobs.size(),gen]{
    self->owned();need(self->generation_==gen&&self->state_==State::visible,"HME result generation/visibility");
    try{consume(self->slot_.pinned_result.first(n));self->state_=State::idle;}
    catch(...){self->state_=State::failed;throw;}
   }};
  generation_=gen;state_=State::prepared;return work;
 }
 // Cancellation before submission only. Not a success proof. Use when
 // owner abandons a prepared fragment before any scheduler execution.
 void abandon_prepared(){owned();need(state_==State::prepared,"HME abandon state");state_=State::failed;}
};
}

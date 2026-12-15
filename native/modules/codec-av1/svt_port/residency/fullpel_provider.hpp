#pragma once
// Fullpel uses the existing R8 completion and segment lifetime mechanism.
// Owner supplies already-admitted physical slots, native holds and current context.
#include "segment_graph.hpp"
#include "fullpel_contract.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <algorithm>
#include <memory>
#include <thread>
namespace r9svt {
struct FullpelArena {FrameBinding binding;uint64_t device;};
struct FullpelSlot {
 uint64_t descriptors,initial,results;
 std::span<r9full::Search> pinned_desc;
 std::span<r9full::Best> pinned_initial,pinned_result;
 void* stream;void* event;
};
template<class Driver=hetero::CudaDriver>
class FullpelProvider:public std::enable_shared_from_this<FullpelProvider<Driver>>{
 enum class State{idle,prepared,submitted,visible,failed};
 Driver& api_;FullpelSlot slot_;void* kernel_;const std::thread::id owner_=std::this_thread::get_id();
 State state_=State::idle;uint64_t generation_=0;
 static void need(bool ok,const char*m){if(!ok)throw std::logic_error(m);}
 static void check(int rc,const char*m){if(rc)throw std::runtime_error(std::string(m)+":"+std::to_string(rc));}
 void owned()const{need(owner_==std::this_thread::get_id(),"Fullpel context owner");}
 struct Range{uint64_t p,n;};
 static bool valid_range(Range a){return a.p&&a.n&&a.p%4==0&&a.n<=UINT64_MAX-a.p;}
 static bool disjoint(Range a,Range b){return valid_range(a)&&valid_range(b)&&(a.p+a.n<=b.p||b.p+b.n<=a.p);}
 std::array<Range,3> device_ranges()const{return {{{slot_.descriptors,slot_.pinned_desc.size_bytes()},{slot_.initial,slot_.pinned_initial.size_bytes()},{slot_.results,slot_.pinned_result.size_bytes()}}};}
 static void validate_ranges(std::array<Range,3> r,uint64_t budget){
  for(size_t i=0;i<r.size();++i){need(valid_range(r[i])&&r[i].n<=budget,"Fullpel slot budget/alignment");budget-=r[i].n;
   for(size_t j=0;j<i;++j)need(disjoint(r[i],r[j]),"Fullpel slot alias");}
 }
public:
 FullpelProvider(Driver& api,FullpelSlot slot,void* kernel,const hetero::ResourceProfile& profile):
 api_(api),slot_(slot),kernel_(kernel){
  auto& c=profile.admitted;
  need(profile.snapshot&&profile.gpu_admitted&&c.valid()&&kernel&&slot.stream&&slot.event,"Fullpel admission");
  size_t n=slot.pinned_desc.size();need(n&&n<=4096&&slot.pinned_initial.size()==85*n&&slot.pinned_result.size()==85*n,"Fullpel capacity");
  validate_ranges(device_ranges(),c[hetero::Resource::device_bytes]);
  validate_ranges({{{reinterpret_cast<uintptr_t>(slot.pinned_desc.data()),slot.pinned_desc.size_bytes()},
  {reinterpret_cast<uintptr_t>(slot.pinned_initial.data()),slot.pinned_initial.size_bytes()},
  {reinterpret_cast<uintptr_t>(slot.pinned_result.data()),slot.pinned_result.size_bytes()}}},c[hetero::Resource::pinned_bytes]);
 }
 bool idle()const{owned();return state_==State::idle;}
 bool failed()const{owned();return state_==State::failed;}
 bool drain_failed()noexcept{if(owner_!=std::this_thread::get_id()||state_!=State::failed)return false;try{return api_.ctx_sync()==0;}catch(...){return false;}}
 // No speculative GPU routing. A native owner must choose the route using
 // measured break-even and actual resident backing before calling prepare.
 hetero::MixedWork prepare(hetero::Id id,FullpelArena src,FullpelArena ref,std::span<const r9full::Search> jobs,
 std::span<const r9full::Best> initial,std::function<void(std::span<const r9full::Best>)> consume){
  owned();need(state_==State::idle&&id&&consume&&!jobs.empty()&&jobs.size()<=slot_.pinned_desc.size()&&initial.size()==jobs.size()*85,"Fullpel prepare state");
  for(auto a:{src,ref}){
   auto b=a.binding;need(b.session&&b.object&&b.epoch&&b.storage&&b.slot&&valid_range({a.device,b.bytes}),"Fullpel arena");
   for(auto r:device_ranges())need(disjoint({a.device,b.bytes},r),"Fullpel writable overlap");
  }
  need(src.binding.session==ref.binding.session,"Fullpel foreign session");
  for(auto q:jobs)need(r9full::valid(q,src.binding.bytes,ref.binding.bytes),"Fullpel geometry");
  need(generation_!=UINT64_MAX,"Fullpel generation exhausted");
  const uint64_t gen=generation_+1;
  auto self=this->shared_from_this();
  std::vector<r9full::Search> desc(jobs.begin(),jobs.end());
  std::vector<r9full::Best> prior(initial.begin(),initial.end());
  hetero::Credits charge{};charge[hetero::Resource::task_slots]=charge[hetero::Resource::event_slots]=1;
  hetero::MixedWork w{id,charge,{},{},{},
   [self,gen]{self->owned();return self->generation_==gen&&self->state_==State::prepared;},
   [self,gen,src,ref,desc=std::move(desc),prior=std::move(prior)](const hetero::Operation& op){
    self->owned();need(self->generation_==gen&&self->state_==State::prepared,"Fullpel submit generation");
    auto launch=[self,src,ref,&desc,&prior]{
     self->state_=State::submitted;auto& s=self->slot_;auto& d=self->api_;
     std::copy(desc.begin(),desc.end(),s.pinned_desc.begin());std::copy(prior.begin(),prior.end(),s.pinned_initial.begin());
     check(d.h2d(s.descriptors,s.pinned_desc.data(),desc.size()*sizeof(r9full::Search),s.stream),"Fullpel descriptors");
     check(d.h2d(s.initial,s.pinned_initial.data(),prior.size()*sizeof(r9full::Best),s.stream),"Fullpel initial best");
     uint64_t a=src.device,b=ref.device,c=s.descriptors,e=s.initial,f=s.results;unsigned n=static_cast<unsigned>(desc.size());
     void* args[]={&a,&b,&c,&e,&f,&n};
     check(d.launch(self->kernel_,n,1,1,256,1,1,0,s.stream,args,nullptr),"Fullpel kernel");
     check(d.d2h(s.pinned_result.data(),s.results,prior.size()*sizeof(r9full::Best),s.stream),"Fullpel readback");
     check(d.record(s.event,s.stream),"Fullpel event");
    };
    auto ready=[self,gen]{need(self->generation_==gen&&self->state_==State::submitted,"Fullpel event generation");int rc=self->api_.query(self->slot_.event);if(rc==600)return false;check(rc,"Fullpel query");self->state_=State::visible;return true;};
    auto abort=[self,gen]{if(self->generation_!=gen)return false;self->state_=State::failed;return self->api_.ctx_sync()==0;};
    return std::make_unique<hetero::CudaCompletion>(op,launch,ready,abort);
   },{},[self,gen,consume=std::move(consume),n=initial.size()]{
    self->owned();need(self->generation_==gen&&self->state_==State::visible,"Fullpel finalize generation/visibility");
    try{consume(self->slot_.pinned_result.first(n));self->state_=State::idle;}catch(...){self->state_=State::failed;throw;}
   }};
  generation_=gen;state_=State::prepared;return w;
 }
 void abandon_prepared(){owned();need(state_==State::prepared,"Fullpel abandon state");state_=State::failed;}
};
}

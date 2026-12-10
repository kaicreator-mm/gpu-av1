#pragma once
#include "hetero/contracts.hpp"
#include "hetero/cuda_driver.hpp"
#include <stdexcept>
#include <thread>
namespace hetero {
// One context owner. Maximum backing is admitted before allocation;
// logical leases suballocate it, with proof-gated retirement by caller.
struct BackingSlotSpec {Location location;uint64_t bytes;};
struct BackingSlotView {void* host{};uint64_t device{};};
struct BackingSlotStats {
 uint64_t reserved_device{},reserved_pinned{},allocations{},frees{},leases{},reuses{},retirements{},allocated_device{},allocated_pinned{},peak_device{},peak_pinned{};
 bool closed{},quarantined{};
};
class CudaBackingSlots {
 struct Slot {BackingSlotSpec spec;BackingSlotView view{};DataVersion last{};bool live{};};
 CudaDriver& api_;std::vector<Slot> slots_;const std::thread::id owner_=std::this_thread::get_id();BackingSlotStats stats_;
 static void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
 static void add(uint64_t& x,uint64_t n,uint64_t cap){need(x<=cap&&n<=cap-x,"backing reservation exceeds admission");x+=n;}
 void owned()const{need(owner_==std::this_thread::get_id()&&!stats_.closed,"backing owner/state");}
public:
 CudaBackingSlots(CudaDriver& api,const ResourceProfile& profile,std::span<const BackingSlotSpec> specs,uint64_t control,uint64_t scratch):api_(api){
  const auto& c=profile.admitted;
  need(profile.snapshot&&profile.gpu_admitted&&c.valid()&&!specs.empty()&&specs.size()<=64,"backing admission");
  need(control<=c[Resource::host_bytes]&&scratch<=c[Resource::scratch_bytes]&&scratch<=c[Resource::device_bytes],"backing control/scratch admission");
  for(auto s:specs){
   need(s.bytes&&s.bytes<=SIZE_MAX&&(s.location==Location::device||s.location==Location::pinned),"backing slot shape");
   if(s.location==Location::device)add(stats_.reserved_device,s.bytes,c[Resource::device_bytes]-scratch);
   else add(stats_.reserved_pinned,s.bytes,c[Resource::pinned_bytes]);
   slots_.push_back({s,{},{},false});
  }
  need(stats_.reserved_pinned<=c[Resource::host_bytes]-control,"backing host total admission");
 }
 CudaBackingSlots(const CudaBackingSlots&)=delete;
 CudaBackingSlots& operator=(const CudaBackingSlots&)=delete;
 // Context owner must explicitly close after actual quiescence.
 BackingSlotView acquire(size_t index,DataVersion id,uint64_t bytes){
  owned();auto& s=slots_.at(index);
  need(id.session&&id.object&&id.version&&!s.live&&bytes&&bytes<=s.spec.bytes,"backing lease extent/state");
  if(s.last.session)need(id.session==s.last.session&&id.object==s.last.object&&id.version>s.last.version,"stale backing version");
  if(!s.view.host&&!s.view.device){
   BackingSlotView a{};int rc=s.spec.location==Location::device?api_.alloc(&a.device,s.spec.bytes):api_.pin(&a.host,s.spec.bytes,0);
   if(rc)throw std::runtime_error("backing allocation failed:"+std::to_string(rc));
   s.view=a;++stats_.allocations;
   if(a.device){stats_.allocated_device+=s.spec.bytes;stats_.peak_device=stats_.allocated_device;}
   else{stats_.allocated_pinned+=s.spec.bytes;stats_.peak_pinned=stats_.allocated_pinned;}
  }else ++stats_.reuses;
  s.last=id;s.live=true;++stats_.leases;return s.view;
 }
 void retire(size_t index,DataVersion id){owned();auto& s=slots_.at(index);need(s.live&&s.last==id,"backing retirement identity");s.live=false;++stats_.retirements;}
 bool idle()const noexcept{for(auto& s:slots_)if(s.live)return false;return true;}
 bool close(bool quiescent,bool aborting)noexcept{
  if(owner_!=std::this_thread::get_id())return false;
  if(stats_.closed)return !stats_.quarantined;
  stats_.closed=true;if(!quiescent){stats_.quarantined=true;return false;}
  bool ok=aborting||idle();
  for(auto& s:slots_){
   if(s.view.device){if(api_.free(s.view.device)==0){++stats_.frees;stats_.allocated_device-=s.spec.bytes;s.view.device=0;}else ok=false;}
   if(s.view.host){if(api_.unpin(s.view.host)==0){++stats_.frees;stats_.allocated_pinned-=s.spec.bytes;s.view.host=nullptr;}else ok=false;}
   s.live=false;
  }
  stats_.quarantined=!ok;return ok;
 }
 BackingSlotStats stats()const noexcept{return stats_;}
};
}

#pragma once
// One explicitly admitted CUDA context owner. Reuse R8 backing reservations;
// no automatic GPU discovery/admission and no per-call context creation.
#include "hetero/cuda_backing_slots.hpp"
#include <algorithm>
#include <atomic>
#include <memory>
#include <string>
#include <thread>
namespace r9svt {
struct LaneSpec{uint64_t device_bytes,pinned_bytes;};
struct ModuleSpec{std::span<const char> image;std::vector<std::string> functions;};
struct LaneView{uint64_t device;void* pinned;uint64_t device_bytes,pinned_bytes;void* stream;void* event;};
class DeviceSession:public std::enable_shared_from_this<DeviceSession>{
 using Slots=hetero::CudaBackingSlots;
 struct Lane{LaneView view{};std::weak_ptr<void> borrower;std::atomic<bool> poison{false};};
 hetero::CudaDriver& api_;const std::thread::id owner_=std::this_thread::get_id();
 hetero::Id id_;std::vector<LaneSpec> specs_;std::vector<uint64_t> frame_sizes_;
 std::vector<std::unique_ptr<Lane>> lanes_;std::vector<void*> modules_;
 std::map<std::string,void*> functions_;
 std::unique_ptr<Slots> backing_;std::vector<hetero::DataVersion> frames_;std::vector<std::shared_ptr<void>> frame_holds_;
 void* context_{};size_t acquired_{};
 bool closed_{},quarantined_{},started_{};
 static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
 static void check(int rc,const char*m){if(rc)throw std::runtime_error(std::string(m)+":"+std::to_string(rc));}
 void owned()const{need(owner_==std::this_thread::get_id(),"session owner thread");}
 void active()const{owned();need(started_&&!closed_&&!quarantined_,"session state");}
 hetero::DataVersion lane_version(size_t i)const{return {id_,i+1,1};}
 size_t frame_index(size_t i)const{return specs_.size()*2+i;}
 DeviceSession(hetero::CudaDriver&api,hetero::Id id,const hetero::ResourceProfile&p,
 std::span<const LaneSpec> lanes,std::span<const uint64_t> frames,uint64_t control):api_(api),id_(id),specs_(lanes.begin(),lanes.end()),frame_sizes_(frames.begin(),frames.end()),frames_(frames.size()),frame_holds_(frames.size()){
  need(id&&p.gpu_admitted&&p.snapshot&&!lanes.empty()&&lanes.size()<=8&&frames.size()<=32,"session admission");
  need(lanes.size()<=p.admitted[hetero::Resource::event_slots]&&lanes.size()<=p.admitted[hetero::Resource::task_slots],"session lane credits");
  std::vector<hetero::BackingSlotSpec> reservations;reservations.reserve(lanes.size()*2+frames.size());
  for(auto s:lanes){need(s.device_bytes&&s.pinned_bytes&&s.device_bytes%8==0&&s.pinned_bytes%8==0,"lane geometry");reservations.push_back({hetero::Location::device,s.device_bytes});reservations.push_back({hetero::Location::pinned,s.pinned_bytes});lanes_.push_back(std::make_unique<Lane>());}
  for(auto n:frames){need(n>0,"frame capacity");reservations.push_back({hetero::Location::device,n});}
  // Frame and lane buffers are precharged exactly once. No separate scratch allocation.
  backing_=std::make_unique<Slots>(api,p,reservations,control,0);
 }
 void start(int ordinal,std::span<const ModuleSpec> mods){
  owned();need(ordinal>=0&&!mods.empty()&&mods.size()<=8,"module configuration");
  // Validate before context creation; this owner must not have another current context.
  for(auto&m:mods){need(!m.image.empty()&&m.image.size()<=16*1024*1024&&m.image.back()==0&&!m.functions.empty()&&m.functions.size()<=16,"PTX configuration");
   for(auto&n:m.functions)need(!n.empty()&&n.size()<=128&&functions_.emplace(n,nullptr).second,"duplicate function");}
  modules_.reserve(mods.size());
  check(api_.init(0),"CUDA init");int device;check(api_.dev(&device,ordinal),"CUDA device");
  check(api_.ctx_create(&context_,0,device),"CUDA context");
  for(auto&m:mods){void* mod=nullptr;check(api_.load(&mod,m.image.data()),"CUDA module");modules_.push_back(mod);
   for(auto&n:m.functions)check(api_.function(&functions_.at(n),mod,n.c_str()),"CUDA function");}
  for(size_t i=0;i<lanes_.size();++i){
   auto&v=lanes_[i]->view;auto s=specs_[i];v.device_bytes=s.device_bytes;v.pinned_bytes=s.pinned_bytes;
   v.device=backing_->acquire(2*i,lane_version(2*i),s.device_bytes).device;++acquired_;
   v.pinned=backing_->acquire(2*i+1,lane_version(2*i+1),s.pinned_bytes).host;++acquired_;
   check(api_.stream_create(&v.stream,1),"CUDA stream");check(api_.event_create(&v.event,2),"CUDA event");
  }started_=true;
 }
public:
 // Caller retains real machine lease and admits profile; session does not
 // acquire a lease or choose GPU solely from discovery. Explicit close on
 // the same thread, before dropping the machine lease or unloading driver.
 static std::shared_ptr<DeviceSession> open(hetero::CudaDriver&api,hetero::Id id,const hetero::ResourceProfile&p,
 std::span<const LaneSpec> lanes,std::span<const uint64_t> frames,uint64_t control,int ordinal,std::span<const ModuleSpec> mods){
  auto s=std::shared_ptr<DeviceSession>(new DeviceSession(api,id,p,lanes,frames,control));
  try{s->start(ordinal,mods);}catch(...){s->close(true);throw;}return s;
 }
 DeviceSession(const DeviceSession&)=delete;DeviceSession&operator=(const DeviceSession&)=delete;
 ~DeviceSession(){if(!closed_&&owner_==std::this_thread::get_id())close(true);}
 void* function(const std::string&name)const{active();return functions_.at(name);}
 // Provider factory returns unique_ptr<P>; shared ownership attaches the
 // lane to all provider callbacks (enable_shared_from_this supported).
 // An abandoned non-idle provider poisons that lane; cannot reuse it.
 template<class P,class Factory>std::shared_ptr<P> attach(size_t i,Factory factory){
  active();auto&l=*lanes_.at(i);need(!l.poison.load()&&l.borrower.expired(),"lane busy/poisoned");
  auto self=shared_from_this();auto p=factory(l.view);need(bool(p),"null provider");
  auto result=std::shared_ptr<P>(p.release(),[self,i](P* x)mutable noexcept{
   // Drop strong session capture at last provider release, even while
   // its weak control block remains in the lane registry.
   auto owner=std::move(self);
   try{if(!x->idle())owner->lanes_[i]->poison.store(true);}catch(...){owner->lanes_[i]->poison.store(true);}delete x;
  });l.borrower=result;return result;
 }
 // Frame slot uses R8 generation checks. Caller holds native reference and
 // provides the original producer/reader proof before retiring it.
 // No async transfer implied. Slot index has fixed native object identity.
 size_t frame_count()const{active();return frames_.size();}
 uint64_t frame_capacity(size_t i)const{active();return frame_sizes_.at(i);}
 hetero::DataVersion frame_version(size_t i,hetero::Id version)const{active();need(i<frames_.size()&&version,"frame identity");return {id_,frame_index(i)+1,version};}
 uint64_t acquire_frame(size_t i,hetero::Id version,uint64_t bytes,std::shared_ptr<void> hold={}){
  active();need(i<frames_.size()&&!frames_[i].session,"frame busy");
  hetero::DataVersion v{id_,frame_index(i)+1,version};
  auto d=backing_->acquire(frame_index(i),v,bytes).device;frames_[i]=v;frame_holds_[i]=std::move(hold);return d;
 }
 void retire_frame(size_t i,hetero::Id version){
  active();need(i<frames_.size()&&frames_[i].session&&frames_[i].version==version,"frame version");
  backing_->retire(frame_index(i),frames_[i]);frames_[i]={};frame_holds_[i].reset();
 }
 hetero::BackingSlotStats backing_stats()const{return backing_->stats();}
 bool quarantined()const noexcept{return quarantined_;}
 // Normal close refuses live borrowers and frames. Aborting permits live
 // frames only after the owner stops native producers; never frees backing
 // if CUDA cannot prove quiescence. Retry close after a transient drain
 // failure is possible; a cleanup failure remains terminal/quarantined.
 bool close(bool aborting=false)noexcept{
  if(owner_!=std::this_thread::get_id())return false;
  if(closed_)return !quarantined_;
  for(auto&l:lanes_)if(!l->borrower.expired()||(!aborting&&l->poison.load()))return false;
  if(!aborting)for(auto v:frames_)if(v.session)return false;
  if(context_&&api_.ctx_sync()!=0){quarantined_=true;return false;}
  bool ok=true;
  try{for(size_t i=0;i<acquired_;++i)backing_->retire(i,lane_version(i));}catch(...){ok=false;}
  if(!backing_->close(true,aborting||!ok))ok=false;
  for(auto&l:lanes_){auto&v=l->view;if(v.event&&api_.event_destroy(v.event))ok=false;if(v.stream&&api_.stream_destroy(v.stream))ok=false;}
  for(auto i=modules_.rbegin();i!=modules_.rend();++i)if(api_.unload(*i))ok=false;
  if(context_&&api_.ctx_destroy(context_))ok=false;
  if(ok){for(auto&h:frame_holds_)h.reset();}
  closed_=true;quarantined_=!ok;return ok;
 }
};
}

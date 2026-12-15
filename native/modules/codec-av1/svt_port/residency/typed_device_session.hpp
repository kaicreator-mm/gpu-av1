#pragma once
// Typed lane binding for the existing R9 providers. DeviceSession owns
// backing and context; native SVT owner still supplies actual ready work.
#include "device_session.hpp"
#include "hme_provider.hpp"
#include "fullpel_provider.hpp"
#include "coeff_provider.hpp"
#include "resident_frames.hpp"
#include "residual_provider.hpp"
namespace r9svt {
enum class LaneKind{hme,fullpel,coeff,upload,residual};
struct LaneRequest{LaneKind kind;unsigned capacity;};
struct LanePlan{
 LaneRequest request;uint64_t bytes,control,second,third;
};
inline uint64_t align8(uint64_t n){if(n>UINT64_MAX-7)throw std::logic_error("lane alignment");return (n+7)&~uint64_t(7);}
inline LanePlan plan_lane(LaneRequest r){
 if(!r.capacity||(r.kind==LaneKind::upload?r.capacity>64*1024*1024:r.capacity>256))throw std::logic_error("lane capacity");
 const uint64_t n=r.capacity;LanePlan p{r,0,0,0,0};
 switch(r.kind){
 case LaneKind::hme:
  p.second=align8(n*sizeof(r9me::Search));p.bytes=align8(p.second+n*sizeof(r9me::Result));
  p.control=4096+n*sizeof(r9me::Search);break;
 case LaneKind::fullpel:
  p.second=align8(n*sizeof(r9full::Search));p.third=align8(p.second+n*85*sizeof(r9full::Best));
  p.bytes=align8(p.third+n*85*sizeof(r9full::Best));p.control=4096+n*(sizeof(r9full::Search)+85*sizeof(r9full::Best));break;
 case LaneKind::coeff:{
  auto a=coefficient_layout(CoeffKind::rdoq,r.capacity,r.capacity*1024,r.capacity,r.capacity,r.capacity);
  auto b=coefficient_layout(CoeffKind::fused,r.capacity,r.capacity*1024,r.capacity,r.capacity,r.capacity);
  p.bytes=align8(std::max(a.end,b.end));
  constexpr uint64_t per=sizeof(LvMapCoeffCost)+sizeof(LvMapEobCost)+sizeof(QuantParams)+sizeof(std::array<int16_t,2>)+sizeof(RdoqDesc)+sizeof(FusedDesc);
  p.control=4096+n*per;break;}
 case LaneKind::residual:{
  auto l=residual_layout(r.capacity,r.capacity*1024,r.capacity,r.capacity,r.capacity);p.bytes=l.end;p.control=4096+n*(sizeof(ResidualDesc)+sizeof(QuantParams)+sizeof(LvMapCoeffCost)+sizeof(LvMapEobCost));break;}
 case LaneKind::upload:p.bytes=align8(n);p.control=4096;break;
 default:throw std::logic_error("lane kind");
 }
 return p;
}
class TypedDeviceSession{
 hetero::CudaDriver&api_;std::shared_ptr<DeviceSession> session_;std::vector<LanePlan> lanes_;hetero::Id snapshot_;
 static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
 const LanePlan& lane(size_t i,LaneKind k)const{auto&p=lanes_.at(i);need(p.request.kind==k,"wrong lane type");return p;}
 hetero::ResourceProfile profile(const LanePlan&p)const{
  hetero::ResourceProfile v{};v.snapshot=snapshot_;v.gpu_admitted=true;
  v.admitted[hetero::Resource::device_bytes]=v.admitted[hetero::Resource::pinned_bytes]=p.bytes;
  v.admitted[hetero::Resource::host_bytes]=p.bytes+p.control;
  v.admitted[hetero::Resource::task_slots]=v.admitted[hetero::Resource::event_slots]=1;return v;
 }
 TypedDeviceSession(hetero::CudaDriver&api,hetero::Id snapshot,std::vector<LanePlan> lanes,std::shared_ptr<DeviceSession> session)
 :api_(api),session_(std::move(session)),lanes_(std::move(lanes)),snapshot_(snapshot){}
public:
 // Caller reserves separate control envelope for SVT graph/host metadata.
 // All lane payload and preparation envelopes are combined exactly once
 // before DeviceSession creates its CUDA context.
 static std::unique_ptr<TypedDeviceSession> open(hetero::CudaDriver&api,hetero::Id id,const hetero::ResourceProfile&admission,
 std::span<const LaneRequest> requests,std::span<const uint64_t> frame_slots,uint64_t owner_control,int ordinal,std::span<const ModuleSpec>modules){
  need(!requests.empty()&&requests.size()<=8,"typed session lane count");
  std::vector<LanePlan> plans;std::vector<LaneSpec> specs;
  uint64_t control=owner_control;unsigned upload_lanes=0;
  for(auto r:requests){if(r.kind==LaneKind::upload)need(++upload_lanes==1,"one upload lane");auto p=plan_lane(r);need(p.control<=UINT64_MAX-control,"control overflow");control+=p.control;plans.push_back(p);specs.push_back({r.kind==LaneKind::upload?8:p.bytes,p.bytes});}
  // Validate required symbol names before allocating context. The actual
  // loader still resolves each exact function inside DeviceSession.
  auto has=[&](const char*n){for(auto&m:modules)for(auto&f:m.functions)if(f==n)return true;return false;};
  for(auto&p:plans)switch(p.request.kind){
   case LaneKind::hme:need(has("r9_me_small")&&has("r9_me_large"),"HME functions");break;
   case LaneKind::fullpel:need(has("r9_fullpel"),"Fullpel function");break;
   case LaneKind::coeff:need(has("r9_rdoq_batch")&&has("r9_fused_coeff"),"coefficient functions");break;
   case LaneKind::upload:break;
   case LaneKind::residual:need(has("r9_fused_residual")||has("r9_fused_residual_cta")||has("r9_fused_residual_cta_quant"),"residual function");break;
  }
  auto session=DeviceSession::open(api,id,admission,specs,frame_slots,control,ordinal,modules);
  return std::unique_ptr<TypedDeviceSession>(new TypedDeviceSession(api,admission.snapshot,std::move(plans),std::move(session)));
 }
 const LanePlan& plan(size_t i)const{return lanes_.at(i);}
 std::shared_ptr<HmeProvider<>> hme(size_t i){
  auto p=lane(i,LaneKind::hme);auto v=profile(p);
  return session_->attach<HmeProvider<>>(i,[&](LaneView l){
   auto* b=static_cast<uint8_t*>(l.pinned);auto n=p.request.capacity;
   HmeSlot s{l.device,l.device+p.second,{reinterpret_cast<r9me::Search*>(b),n},{reinterpret_cast<r9me::Result*>(b+p.second),n},l.stream,l.event};
   return std::make_unique<HmeProvider<>>(api_,s,session_->function("r9_me_small"),session_->function("r9_me_large"),v);
  });
 }
 std::shared_ptr<FullpelProvider<>> fullpel(size_t i){
  auto p=lane(i,LaneKind::fullpel);auto v=profile(p);
  return session_->attach<FullpelProvider<>>(i,[&](LaneView l){
   auto*b=static_cast<uint8_t*>(l.pinned);size_t n=p.request.capacity;
   FullpelSlot s{l.device,l.device+p.second,l.device+p.third,{reinterpret_cast<r9full::Search*>(b),n},{reinterpret_cast<r9full::Best*>(b+p.second),n*85},{reinterpret_cast<r9full::Best*>(b+p.third),n*85},l.stream,l.event};
   return std::make_unique<FullpelProvider<>>(api_,s,session_->function("r9_fullpel"),v);
  });
 }
 std::shared_ptr<CoeffProvider<>> coeff(size_t i){
  auto p=lane(i,LaneKind::coeff);auto v=profile(p);
  return session_->attach<CoeffProvider<>>(i,[&](LaneView l){
   CoeffSlot s{l.device,{static_cast<uint8_t*>(l.pinned),size_t(l.pinned_bytes)},l.stream,l.event};
   return std::make_unique<CoeffProvider<>>(api_,s,session_->function("r9_rdoq_batch"),session_->function("r9_fused_coeff"),v);
  });
 }
 std::shared_ptr<ResidualProvider> residual(size_t i,unsigned cta=0){
  auto p=lane(i,LaneKind::residual);return session_->attach<ResidualProvider>(i,[&](LaneView l){return std::make_unique<ResidualProvider>(api_,l,session_->function(cta==2?"r9_fused_residual_cta_quant":cta==1?"r9_fused_residual_cta":"r9_fused_residual"),p.request.capacity,cta!=0);});
 }
 std::shared_ptr<ResidentFrames> upload(size_t i){
  lane(i,LaneKind::upload);return session_->attach<ResidentFrames>(i,[&](LaneView l){return std::make_unique<ResidentFrames>(api_,session_,l);});
 }
 uint64_t acquire_frame(size_t i,hetero::Id version,uint64_t bytes){for(auto&p:lanes_)need(p.request.kind!=LaneKind::upload,"raw frame access disabled");return session_->acquire_frame(i,version,bytes);}
 void retire_frame(size_t i,hetero::Id version){for(auto&p:lanes_)need(p.request.kind!=LaneKind::upload,"raw frame access disabled");session_->retire_frame(i,version);}
 bool close(bool aborting=false)noexcept{return session_->close(aborting);}
 hetero::BackingSlotStats backing_stats()const{return session_->backing_stats();}
};
}

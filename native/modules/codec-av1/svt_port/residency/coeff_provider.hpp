#pragma once
// B02/B03 coefficient transport on R8 completion proof. One precharged
// staging/device slot. Native owner selects already-ready independent TXBs
// and supplies valid rate tables and controls; no live readiness inference.
#include "segment_graph.hpp"
#include "fused_coeff.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <algorithm>
#include <cstring>
#include <memory>
#include <thread>
namespace r9svt {
enum class CoeffKind {rdoq,fused};
struct RdoqDesc{Txb txb;uint32_t coeff_off,scan_off,iq_off,rate_index,eob_rate_index,dq_off;};
struct FusedDesc{FuseJob job;uint32_t coeff_off,scan_off,quant_index,rate_index,eob_rate_index;};
static_assert(sizeof(Txb)==72 && sizeof(RdoqDesc)==96 && sizeof(FuseJob)==92 && sizeof(FusedDesc)==112 && sizeof(FuseResult)==20 && sizeof(QuantParams)==28);
struct CoeffInput{
 FuseJob job;QuantParams quant;
 std::span<const TranLow> coeff,q,dq;
 std::span<const int16_t> scan;
 const LvMapCoeffCost* cost;const LvMapEobCost* ec;
};
struct CoeffSlot{uint64_t device;std::span<uint8_t> pinned;void* stream;void* event;};
struct CoeffOutput{
 std::span<const TranLow> q,dq;
 std::span<const uint16_t> eobs;
 std::span<const FuseResult> fused;
};
struct CoeffLayout{
 size_t desc,c,scan,quant,rate,ec,q,dq,out,input_end,end;
 unsigned count,coeffs;
};
inline void coeff_need(bool b,const char*m){if(!b)throw std::logic_error(m);}
inline CoeffLayout coefficient_layout(CoeffKind kind,unsigned count,unsigned coeffs,unsigned rates,unsigned ecs,unsigned quants){
 coeff_need(count&&count<=256&&coeffs&&coeffs<=count*1024&&rates&&rates<=count&&ecs&&ecs<=count&&quants&&quants<=count,"coefficient layout");
 size_t p=0;auto take=[&](size_t n){p=(p+7)&~size_t(7);auto o=p;p+=n;return o;};
 CoeffLayout l{};
 l.count=count;l.coeffs=coeffs;
 l.desc=take(count*(kind==CoeffKind::rdoq?sizeof(RdoqDesc):sizeof(FusedDesc)));
 l.c=take(coeffs*sizeof(TranLow));l.scan=take(coeffs*sizeof(int16_t));
 l.quant=take(quants*(kind==CoeffKind::rdoq?4:sizeof(QuantParams)));
 l.rate=take(rates*sizeof(LvMapCoeffCost));l.ec=take(ecs*sizeof(LvMapEobCost));
 l.q=take(coeffs*sizeof(TranLow));l.input_end=l.q;l.dq=take(coeffs*sizeof(TranLow));
 l.out=take(count*(kind==CoeffKind::rdoq?sizeof(uint16_t):sizeof(FuseResult)));
 l.end=p;
 return l;
}
struct CoeffPackStats{CoeffLayout layout{};unsigned rates{},ecs{},quants{};};
template<class T> unsigned intern(std::vector<T>&v,const T&x){
 for(unsigned i=0;i<v.size();++i)if(std::memcmp(&v[i],&x,sizeof(T))==0)return i;
 v.push_back(x);return unsigned(v.size()-1);
}
// Conservative current qualified host scope; external owner certifies exact
// native coefficient and rate-table provenance. No arbitrary user inputs.
inline void check_coeff(CoeffKind k,const CoeffInput&in){
 const auto& t=in.job.txb;
 coeff_need(t.tx_size<19&&t.tx_type<16&&t.n&&t.n<=1024&&
 t.n==unsigned(get_txb_wide_tab[t.tx_size]*get_txb_high_tab[t.tx_size])&&
 t.shift==unsigned(av1_get_tx_scale_tab[t.tx_size])&&t.plane<2&&t.is_inter==0&&
 t.fast==0&&t.use_sharpness==0&&t.has_iq==0&&t.delta_q_present<=1&&
 t.txb_skip_context>=0&&t.txb_skip_context<13&&t.dc_sign_context>=0&&t.dc_sign_context<3&&
 in.cost&&in.ec&&in.coeff.size()==t.n&&in.scan.size()==t.n,"coefficient scope");
 std::array<bool,1024> seen{};for(int s:in.scan){coeff_need(s>=0&&unsigned(s)<t.n&&!seen[s],"scan permutation");seen[s]=true;}
 coeff_need(in.quant.dequant[0]>0&&in.quant.dequant[1]>0,"dequant");
 if(k==CoeffKind::rdoq)coeff_need(t.eob>0&&t.eob<=t.n&&in.q.size()==t.n&&in.dq.size()==t.n,"RDOQ extent");
 else coeff_need(in.job.fp==1&&in.job.tx_pixels>=t.n&&in.job.update_context<=1,"fused scope");
}
template<class Driver=hetero::CudaDriver>
class CoeffProvider:public std::enable_shared_from_this<CoeffProvider<Driver>>{
 enum class State{idle,prepared,submitted,visible,failed};
 Driver& api_;CoeffSlot slot_;void* rdoq_;void* fused_;const std::thread::id owner_=std::this_thread::get_id();
 State state_=State::idle;uint64_t generation_=0;uint64_t control_budget_{};
 void owned()const{coeff_need(owner_==std::this_thread::get_id(),"coefficient context owner");}
 static void check(int rc,const char*m){if(rc)throw std::runtime_error(std::string(m)+":"+std::to_string(rc));}
public:
 CoeffProvider(Driver& api,CoeffSlot slot,void*r,void*f,const hetero::ResourceProfile&profile):api_(api),slot_(slot),rdoq_(r),fused_(f){
  auto& c=profile.admitted;auto n=slot.pinned.size();
  coeff_need(profile.snapshot&&profile.gpu_admitted&&c.valid()&&r&&f&&slot.stream&&slot.event&&slot.device&&slot.device%8==0&&
  n&&n<=16*1024*1024&&n<=UINT64_MAX-slot.device&&reinterpret_cast<uintptr_t>(slot.pinned.data())%8==0&&n<=UINTPTR_MAX-reinterpret_cast<uintptr_t>(slot.pinned.data())&&
  n<=c[hetero::Resource::pinned_bytes]&&n<=c[hetero::Resource::device_bytes]&&n<=c[hetero::Resource::host_bytes],"coefficient admission");
  control_budget_=c[hetero::Resource::host_bytes]-n;
 }
 bool idle()const{owned();return state_==State::idle;}
 bool failed()const{owned();return state_==State::failed;}
 bool drain_failed()noexcept{if(owner_!=std::this_thread::get_id()||state_!=State::failed)return false;try{return api_.ctx_sync()==0;}catch(...){return false;}}
 // Input arrays are copied once while preparing; the physical slot is not
 // writable by any other owner until proof. Byte-identical table interning
 // reduces transport, not a cross-batch device cache.
 hetero::MixedWork prepare(hetero::Id id,CoeffKind kind,std::span<const CoeffInput> jobs,std::function<void(CoeffOutput)> consume,CoeffPackStats* packed=nullptr){
  owned();coeff_need(id&&consume&&state_==State::idle&&!jobs.empty()&&jobs.size()<=256&&generation_!=UINT64_MAX,"coefficient prepare state");
  std::vector<LvMapCoeffCost> rates;std::vector<LvMapEobCost> ecs;std::vector<QuantParams> params;
  std::vector<std::array<int16_t,2>> dequants;std::vector<RdoqDesc> rd;std::vector<FusedDesc> fd;
  // Pre-admit bounded packing metadata before allocation. All arrays reserve once.
  constexpr uint64_t per=sizeof(LvMapCoeffCost)+sizeof(LvMapEobCost)+sizeof(QuantParams)+sizeof(std::array<int16_t,2>)+sizeof(RdoqDesc)+sizeof(FusedDesc);
  coeff_need(control_budget_>=4096&&jobs.size()<=(control_budget_-4096)/per,"coefficient control budget");
  rates.reserve(jobs.size());ecs.reserve(jobs.size());params.reserve(jobs.size());dequants.reserve(jobs.size());rd.reserve(jobs.size());fd.reserve(jobs.size());
  unsigned off=0;
  for(auto& j:jobs){
   check_coeff(kind,j);unsigned r=intern(rates,*j.cost),e=intern(ecs,*j.ec);
   if(kind==CoeffKind::rdoq){std::array<int16_t,2>d{j.quant.dequant[0],j.quant.dequant[1]};unsigned p=intern(dequants,d);rd.push_back({j.job.txb,off,off,0,r,e,p*2});}
   else{unsigned p=intern(params,j.quant);fd.push_back({j.job,off,off,p,r,e});}
   off+=j.job.txb.n;
  }
  auto l=coefficient_layout(kind,jobs.size(),off,rates.size(),ecs.size(),kind==CoeffKind::rdoq?dequants.size():params.size());
  coeff_need(l.end<=slot_.pinned.size(),"coefficient slot capacity");
  // Pack directly into the exclusively reserved pinned slot. No second
  // whole-batch host copy. Reject inputs aliasing writable staging.
  auto base=reinterpret_cast<uintptr_t>(slot_.pinned.data());auto extent=slot_.pinned.size();
  auto separate=[&](const void*p,size_t n){if(!n)return true;auto a=reinterpret_cast<uintptr_t>(p);return a&&n<=UINTPTR_MAX-a&&(a+n<=base||base+extent<=a);};
  for(auto& j:jobs)coeff_need(separate(j.coeff.data(),j.coeff.size_bytes())&&separate(j.scan.data(),j.scan.size_bytes())&&separate(j.q.data(),j.q.size_bytes())&&separate(j.dq.data(),j.dq.size_bytes())&&separate(j.cost,sizeof(*j.cost))&&separate(j.ec,sizeof(*j.ec)),"coefficient staging alias");
  auto put=[&](size_t o,const void*p,size_t n){std::memcpy(slot_.pinned.data()+o,p,n);};
  std::memset(slot_.pinned.data(),0,l.end);
  if(kind==CoeffKind::rdoq){put(l.desc,rd.data(),rd.size()*sizeof(RdoqDesc));put(l.quant,dequants.data(),dequants.size()*4);}
  else{put(l.desc,fd.data(),fd.size()*sizeof(FusedDesc));put(l.quant,params.data(),params.size()*sizeof(QuantParams));}
  put(l.rate,rates.data(),rates.size()*sizeof(LvMapCoeffCost));put(l.ec,ecs.data(),ecs.size()*sizeof(LvMapEobCost));
  off=0;for(auto& j:jobs){
   size_t n=j.job.txb.n;put(l.c+off*4,j.coeff.data(),n*4);put(l.scan+off*2,j.scan.data(),n*2);
   if(kind==CoeffKind::rdoq){put(l.q+off*4,j.q.data(),n*4);put(l.dq+off*4,j.dq.data(),n*4);}off+=n;
  }
  auto self=this->shared_from_this();auto gen=generation_+1;hetero::Credits charge{};charge[hetero::Resource::task_slots]=charge[hetero::Resource::event_slots]=1;
  hetero::MixedWork w{id,charge,{},{},{},[self,gen]{self->owned();return self->generation_==gen&&self->state_==State::prepared;},
   [self,gen,l,kind](const hetero::Operation&op){
    self->owned();coeff_need(self->generation_==gen&&self->state_==State::prepared,"coefficient submit generation");
    auto launch=[self,l,kind]{
     self->state_=State::submitted;auto&s=self->slot_;auto&d=self->api_;
     size_t input=kind==CoeffKind::rdoq?l.out:l.input_end;
     check(d.h2d(s.device,s.pinned.data(),input,s.stream),"coefficient upload");
     uint64_t desc=s.device+l.desc,c=s.device+l.c,q=s.device+l.q,dq=s.device+l.dq,scan=s.device+l.scan,p=s.device+l.quant,iq=0,rate=s.device+l.rate,ec=s.device+l.ec,out=s.device+l.out;
     unsigned n=l.count;
     void* ra[]={&desc,&n,&c,&q,&dq,&scan,&p,&iq,&rate,&ec,&out};
     void* fa[]={&desc,&n,&c,&q,&dq,&scan,&p,&rate,&ec,&out};
     check(d.launch(kind==CoeffKind::rdoq?self->rdoq_:self->fused_,(n+127)/128,1,1,128,1,1,0,s.stream,kind==CoeffKind::rdoq?ra:fa,nullptr),"coefficient kernel");
     check(d.d2h(s.pinned.data()+l.q,q,l.end-l.q,s.stream),"coefficient readback");
     check(d.record(s.event,s.stream),"coefficient event");
    };
    auto ready=[self,gen]{coeff_need(self->generation_==gen&&self->state_==State::submitted,"coefficient event generation");int rc=self->api_.query(self->slot_.event);if(rc==600)return false;check(rc,"coefficient query");self->state_=State::visible;return true;};
    auto abort=[self,gen]{if(self->generation_!=gen)return false;self->state_=State::failed;return self->api_.ctx_sync()==0;};
    return std::make_unique<hetero::CudaCompletion>(op,launch,ready,abort);
   },{},[self,gen,l,kind,consume=std::move(consume)]{
    self->owned();coeff_need(self->generation_==gen&&self->state_==State::visible,"coefficient finalize generation");
    auto* p=self->slot_.pinned.data();CoeffOutput v{{reinterpret_cast<const TranLow*>(p+l.q),l.coeffs},{reinterpret_cast<const TranLow*>(p+l.dq),l.coeffs},{},{}};
    if(kind==CoeffKind::rdoq)v.eobs={reinterpret_cast<const uint16_t*>(p+l.out),l.count};else v.fused={reinterpret_cast<const FuseResult*>(p+l.out),l.count};
    try{consume(v);self->state_=State::idle;}catch(...){self->state_=State::failed;throw;}
   }};
  generation_=gen;state_=State::prepared;if(packed)*packed={l,unsigned(rates.size()),unsigned(ecs.size()),unsigned(kind==CoeffKind::rdoq?dequants.size():params.size())};return w;
 }
 void abandon_prepared(){owned();coeff_need(state_==State::prepared,"coefficient abandon");state_=State::failed;}
};
}

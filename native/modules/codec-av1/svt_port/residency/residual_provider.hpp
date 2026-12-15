#pragma once
// B03 bounded residual chain provider. The caller certifies native DCT
// geometry and quantization admission; this does not make the SATD decision.
#include "device_session.hpp"
#include "coeff_provider.hpp"
#include "fused_residual.hpp"
namespace r9svt {
struct ResidualDesc{FuseJob job;uint32_t res_off,res_stride,n,shape,coeff_off,scratch_off,scan_off,quant_index,rate_index,eob_rate_index;};
static_assert(sizeof(ResidualDesc)==132);
struct ResidualInput{CoeffInput coeff;std::span<const int16_t> residual;unsigned n,shape;};
struct ResidualOutput{std::span<const TranLow> c,q,d;std::span<const FuseResult> result;};
struct ResidualLayout{size_t desc,res,scan,quant,rate,ec,c,q,d,out,scratch,end;unsigned count,coeffs;};
inline ResidualLayout residual_layout(unsigned jobs,unsigned n,unsigned rates,unsigned ecs,unsigned quants){
 coeff_need(jobs&&jobs<=32&&n&&n<=jobs*1024&&rates&&rates<=jobs&&ecs&&ecs<=jobs&&quants&&quants<=jobs,"residual layout");
 size_t p=0;auto take=[&](size_t bytes){p=(p+7)&~size_t(7);auto x=p;p+=bytes;return x;};
 ResidualLayout l{};l.count=jobs;l.coeffs=n;
 l.desc=take(jobs*sizeof(ResidualDesc));l.res=take(n*2);l.scan=take(n*2);l.quant=take(quants*sizeof(QuantParams));
 l.rate=take(rates*sizeof(LvMapCoeffCost));l.ec=take(ecs*sizeof(LvMapEobCost));
 l.c=take(n*4);l.q=take(n*4);l.d=take(n*4);l.out=take(jobs*sizeof(FuseResult));l.scratch=take(n*4);l.end=(p+7)&~size_t(7);return l;
}
class ResidualProvider:public std::enable_shared_from_this<ResidualProvider>{
 hetero::CudaDriver& api;LaneView lane;void*fn;unsigned capacity;bool cta;
 enum class State{idle,prepared,submitted,visible,failed};State state=State::idle;
 const std::thread::id owner=std::this_thread::get_id();uint64_t gen=0;
 void owned()const{coeff_need(owner==std::this_thread::get_id(),"residual owner");}
 static void check(int rc,const char*m){if(rc)throw std::runtime_error(std::string(m)+":"+std::to_string(rc));}
public:
 ResidualProvider(hetero::CudaDriver&a,LaneView l,void*f,unsigned cap,bool parallel_dct=false):api(a),lane(l),fn(f),capacity(cap),cta(parallel_dct){
  auto max=residual_layout(cap,cap*1024,cap,cap,cap);
  coeff_need(fn&&lane.pinned&&lane.device&&lane.stream&&lane.event&&lane.pinned_bytes>=max.end&&lane.device_bytes>=max.end,"residual lane");
 }
 bool idle()const{owned();return state==State::idle;}
 hetero::MixedWork prepare(hetero::Id id,std::span<const ResidualInput> jobs,std::function<void(ResidualOutput)> consume,ResidualLayout* layout=nullptr){
  owned();coeff_need(id&&consume&&state==State::idle&&!jobs.empty()&&jobs.size()<=capacity&&gen!=UINT64_MAX,"residual prepare");
  std::vector<ResidualDesc> desc;std::vector<QuantParams> params;std::vector<LvMapCoeffCost> rates;std::vector<LvMapEobCost> ecs;
  desc.reserve(jobs.size());params.reserve(jobs.size());rates.reserve(jobs.size());ecs.reserve(jobs.size());
  unsigned off=0;
  for(auto&j:jobs){
   auto&in=j.coeff;check_coeff(CoeffKind::fused,in);
   coeff_need((j.n==4||j.n==8||j.n==16||j.n==32)&&j.shape<4&&in.job.txb.tx_type==0&&in.job.txb.tx_size<4&&j.n==(4u<<in.job.txb.tx_size)&&j.n*j.n==in.job.txb.n&&j.residual.size()==in.job.txb.n,"residual geometry");
   // CoeffInput's coefficient vector is the native reference provenance;
   // never upload it: the device must produce its own coefficients.
   desc.push_back({in.job,off,j.n,j.n,j.shape,off,off,off,intern(params,in.quant),intern(rates,*in.cost),intern(ecs,*in.ec)});
   off+=in.job.txb.n;
  }
  auto l=residual_layout(jobs.size(),off,rates.size(),ecs.size(),params.size());
  auto*p=static_cast<uint8_t*>(lane.pinned);auto base=reinterpret_cast<uintptr_t>(p);
  auto separate=[&](const void*v,size_t n){auto a=reinterpret_cast<uintptr_t>(v);return a&&n<=UINTPTR_MAX-a&&(a+n<=base||base+lane.pinned_bytes<=a);};
  for(auto&j:jobs)coeff_need(separate(j.residual.data(),j.residual.size_bytes())&&separate(j.coeff.scan.data(),j.coeff.scan.size_bytes()),"residual staging alias");
  auto put=[&](size_t o,const void*v,size_t n){std::memcpy(p+o,v,n);};std::memset(p,0,l.end);
  put(l.desc,desc.data(),desc.size()*sizeof(ResidualDesc));put(l.quant,params.data(),params.size()*sizeof(QuantParams));
  put(l.rate,rates.data(),rates.size()*sizeof(LvMapCoeffCost));put(l.ec,ecs.data(),ecs.size()*sizeof(LvMapEobCost));
  off=0;for(auto&j:jobs){auto n=j.coeff.job.txb.n;put(l.res+off*2,j.residual.data(),n*2);put(l.scan+off*2,j.coeff.scan.data(),n*2);off+=n;}
  auto self=shared_from_this();auto g=++gen;hetero::Credits charge{};charge[hetero::Resource::task_slots]=charge[hetero::Resource::event_slots]=1;
  hetero::MixedWork w{id,charge,{},{},{},[self,g]{self->owned();return self->state==State::prepared&&self->gen==g;},
   [self,g,l](const hetero::Operation&op){
    self->owned();coeff_need(self->gen==g&&self->state==State::prepared,"residual generation");
    auto launch=[self,l]{
     self->state=State::submitted;auto&v=self->lane;auto&d=self->api;
     check(d.h2d(v.device,v.pinned,l.c,v.stream),"residual upload");
     uint64_t desc=v.device+l.desc,res=v.device+l.res,c=v.device+l.c,scratch=v.device+l.scratch,q=v.device+l.q,dq=v.device+l.d,scan=v.device+l.scan,params=v.device+l.quant,rate=v.device+l.rate,ec=v.device+l.ec,out=v.device+l.out;unsigned n=l.count;
     void* args[]={&desc,&n,&res,&c,&scratch,&q,&dq,&scan,&params,&rate,&ec,&out};
     check(d.launch(self->fn,self->cta?n:(n+127)/128,1,1,self->cta?32:128,1,1,0,v.stream,args,nullptr),"residual kernel");
     check(d.d2h(static_cast<uint8_t*>(v.pinned)+l.c,c,l.scratch-l.c,v.stream),"residual readback");check(d.record(v.event,v.stream),"residual event");
    };
    auto ready=[self,g]{coeff_need(self->gen==g&&self->state==State::submitted,"residual event generation");int rc=self->api.query(self->lane.event);if(rc==600)return false;check(rc,"residual query");self->state=State::visible;return true;};
    auto abort=[self,g]{if(self->gen!=g)return false;self->state=State::failed;return self->api.ctx_sync()==0;};
    return std::make_unique<hetero::CudaCompletion>(op,launch,ready,abort);
   },{},[self,g,l,consume=std::move(consume)]{
    self->owned();coeff_need(self->gen==g&&self->state==State::visible,"residual finalize");auto*p=static_cast<const uint8_t*>(self->lane.pinned);
    try{consume({{reinterpret_cast<const TranLow*>(p+l.c),l.coeffs},{reinterpret_cast<const TranLow*>(p+l.q),l.coeffs},{reinterpret_cast<const TranLow*>(p+l.d),l.coeffs},{reinterpret_cast<const FuseResult*>(p+l.out),l.count}});self->state=State::idle;}catch(...){self->state=State::failed;throw;}
   }};
  state=State::prepared;if(layout)*layout=l;return w;
 }
};
}

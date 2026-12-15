#include "fullpel_contract.hpp"
#include "me_contract.hpp"
#include "residual_cta.hpp"
// Test-only driver DSO: never load on an actual GPU run.
#include <cstdlib>
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <atomic>
#include <thread>
static std::atomic<int> owner_gate{0};
static int live=0,calls=0,fail_at=0,sync_fail=0,transfer=0;
static int transfer_fault=0,fail_launch=0,full_symbol=0,rd_symbol=0,fu_symbol=0,residual_symbol=0,cta_symbol=0,cta_quant_symbol=0;
static int take(void**p,size_t n){if(++calls==fail_at)return 2;*p=malloc(n?n:1);if(!*p)return 2;++live;return 0;}
static int drop(void*p){if(!p)return 1;free(p);--live;return 0;}
struct FakeRdDesc{Txb txb;uint32_t coeff_off,scan_off,iq_off,rate_index,eob_rate_index,dq_off;};
static_assert(sizeof(FakeRdDesc)==96);
extern "C"{
void r9_fake_owner_gate_set(int x){owner_gate.store(x);}
int r9_fake_owner_gate_get(){return owner_gate.load();}
int r9_fake_coeff_capable(){return 1;}
int r9_fake_residual_capable(){return 1;}
void r9_fake_transfer(int t){transfer=t;}void r9_fake_transfer_fault(int phase){transfer_fault=phase;}void r9_fake_launch_failure(int f){fail_launch=f;}
int r9_fake_live(){return live;}void r9_fake_reset(int f){calls=0;fail_at=f;sync_fail=0;}void r9_fake_sync_fail(int f){sync_fail=f;}
int cuInit(unsigned){return 0;}int cuDeviceGet(int*d,int n){*d=n;return 0;}int cuDeviceGetAttribute(int*,int,int){return 0;}
int cuCtxCreate_v2(void**p,unsigned,int){return take(p,1);}int cuCtxDestroy_v2(void*p){return drop(p);}int cuCtxSynchronize(){if(owner_gate==3){owner_gate=4;while(owner_gate==4)std::this_thread::yield();}return sync_fail?719:0;}
int cuModuleLoadData(void**p,const void*){return take(p,1);}int cuModuleUnload(void*p){return drop(p);}int cuModuleGetFunction(void**p,void*m,const char*n){if(strcmp(n,"r9_fullpel")==0)*p=&full_symbol;else if(strcmp(n,"r9_rdoq_batch")==0)*p=&rd_symbol;else if(strcmp(n,"r9_fused_coeff")==0)*p=&fu_symbol;else if(strcmp(n,"r9_fused_residual")==0)*p=&residual_symbol;else if(strcmp(n,"r9_fused_residual_cta")==0)*p=&cta_symbol;else if(strcmp(n,"r9_fused_residual_cta_quant")==0)*p=&cta_quant_symbol;else *p=m;return 0;}int cuFuncGetAttribute(int*,int,void*){return 0;}
int cuMemAlloc_v2(uint64_t*p,size_t n){void*v=nullptr;int r=take(&v,n);*p=reinterpret_cast<uintptr_t>(v);return r;}
int cuMemFree_v2(uint64_t p){return drop(reinterpret_cast<void*>(p));}int cuMemHostAlloc(void**p,size_t n,unsigned){return take(p,n);}int cuMemFreeHost(void*p){return drop(p);}
int cuStreamCreate(void**p,unsigned){return take(p,1);}int cuStreamDestroy_v2(void*p){return drop(p);}
int cuEventCreate(void**p,unsigned){int r=take(p,sizeof(unsigned));if(!r)*static_cast<unsigned*>(*p)=0;return r;}int cuEventDestroy_v2(void*p){return drop(p);}
int cuMemcpyHtoD_v2(uint64_t,const void*,size_t){return 999;}int cuMemcpyHtoDAsync_v2(uint64_t d,const void*s,size_t n,void*){if(!transfer||transfer_fault==1)return 999;memcpy(reinterpret_cast<void*>(d),s,n);return 0;}
int cuMemcpyDtoHAsync_v2(void*d,uint64_t s,size_t n,void*){if(!transfer||transfer_fault==3)return 999;memcpy(d,reinterpret_cast<void*>(s),n);return 0;}int cuMemsetD8Async(uint64_t,unsigned char,size_t,void*){return 999;}
int cuMemcpyDtoDAsync_v2(uint64_t,uint64_t,size_t,void*){return 999;}int cuStreamWaitEvent(void*,void*,unsigned){return 999;}int cuEventElapsedTime(float*,void*,void*){return 999;}
int cuLaunchKernel(void*fn,unsigned gx,unsigned gy,unsigned gz,unsigned bx,unsigned by,unsigned bz,unsigned,void*,void**a,void**){
 if(!transfer||fail_launch||transfer_fault==2)return 999;
 if(fn==&rd_symbol){
  auto addr=[&](int i){return *static_cast<uint64_t*>(a[i]);};unsigned n=*static_cast<unsigned*>(a[1]);
  auto*j=reinterpret_cast<const FakeRdDesc*>(addr(0));auto*c=reinterpret_cast<const TranLow*>(addr(2));auto*q=reinterpret_cast<TranLow*>(addr(3));auto*d=reinterpret_cast<TranLow*>(addr(4));auto*scan=reinterpret_cast<const int16_t*>(addr(5));auto*p=reinterpret_cast<const int16_t*>(addr(6));auto*r=reinterpret_cast<const LvMapCoeffCost*>(addr(8));auto*e=reinterpret_cast<const LvMapEobCost*>(addr(9));auto*out=reinterpret_cast<uint16_t*>(addr(10));
  for(unsigned i=0;i<n;++i){auto z=j[i];uint16_t eob=z.txb.eob;optimize(z.txb,c+z.coeff_off,q+z.coeff_off,d+z.coeff_off,&eob,scan+z.scan_off,p+z.dq_off,nullptr,r+z.rate_index,e+z.eob_rate_index);out[i]=eob;}return 0;
 }
 if(fn==&residual_symbol||fn==&cta_symbol||fn==&cta_quant_symbol){
  unsigned count=*static_cast<unsigned*>(a[1]);if(!count||gy!=1||gz!=1||by!=1||bz!=1||(fn!=&residual_symbol?(gx!=count||bx!=32):(gx!=(count+127)/128||bx!=128)))return 999;
  struct Desc{FuseJob job;uint32_t res_off,res_stride,n,shape,coeff_off,scratch_off,scan_off,quant_index,rate_index,eob_rate_index;};static_assert(sizeof(Desc)==132);
  auto addr=[&](int i){return *static_cast<uint64_t*>(a[i]);};unsigned n=*static_cast<unsigned*>(a[1]);
  auto*j=reinterpret_cast<const Desc*>(addr(0));auto*r=reinterpret_cast<const int16_t*>(addr(2));auto*c=reinterpret_cast<TranLow*>(addr(3));auto*scratch=reinterpret_cast<TranLow*>(addr(4));auto*q=reinterpret_cast<TranLow*>(addr(5));auto*d=reinterpret_cast<TranLow*>(addr(6));auto*scan=reinterpret_cast<const int16_t*>(addr(7));auto*p=reinterpret_cast<const QuantParams*>(addr(8));auto*rate=reinterpret_cast<const LvMapCoeffCost*>(addr(9));auto*ec=reinterpret_cast<const LvMapEobCost*>(addr(10));auto*out=reinterpret_cast<FuseResult*>(addr(11));
  for(unsigned i=0;i<n;++i){auto z=j[i];if(fn!=&residual_symbol){r9tx::cta_transform_host(r+z.res_off,z.res_stride,z.n,z.shape,c+z.coeff_off);out[i]=(fn==&cta_quant_symbol?fuse_cta_quant_host:fuse)(z.job,p[z.quant_index],c+z.coeff_off,q+z.coeff_off,d+z.coeff_off,scan+z.scan_off,rate+z.rate_index,ec+z.eob_rate_index);}else out[i]=fuse_residual(z.job,p[z.quant_index],r+z.res_off,z.res_stride,z.n,z.shape,c+z.coeff_off,scratch+z.scratch_off,q+z.coeff_off,d+z.coeff_off,scan+z.scan_off,rate+z.rate_index,ec+z.eob_rate_index);}return 0;
 }
 if(fn==&fu_symbol){
  struct Desc{FuseJob job;uint32_t coeff_off,scan_off,quant_index,rate_index,eob_rate_index;};static_assert(sizeof(Desc)==112);
  auto addr=[&](int i){return *static_cast<uint64_t*>(a[i]);};unsigned n=*static_cast<unsigned*>(a[1]);
  auto*j=reinterpret_cast<const Desc*>(addr(0));auto*c=reinterpret_cast<const TranLow*>(addr(2));auto*q=reinterpret_cast<TranLow*>(addr(3));auto*d=reinterpret_cast<TranLow*>(addr(4));auto*scan=reinterpret_cast<const int16_t*>(addr(5));auto*p=reinterpret_cast<const QuantParams*>(addr(6));auto*r=reinterpret_cast<const LvMapCoeffCost*>(addr(7));auto*e=reinterpret_cast<const LvMapEobCost*>(addr(8));auto*out=reinterpret_cast<FuseResult*>(addr(9));
  for(unsigned i=0;i<n;++i){auto z=j[i];out[i]=fuse(z.job,p[z.quant_index],c+z.coeff_off,q+z.coeff_off,d+z.coeff_off,scan+z.scan_off,r+z.rate_index,e+z.eob_rate_index);}return 0;
 }
 if(fn==&full_symbol){
  auto src=*static_cast<uint64_t*>(a[0]),ref=*static_cast<uint64_t*>(a[1]),desc=*static_cast<uint64_t*>(a[2]),prior=*static_cast<uint64_t*>(a[3]),out=*static_cast<uint64_t*>(a[4]);auto n=*static_cast<unsigned*>(a[5]);
  auto*j=reinterpret_cast<r9full::Search*>(desc);auto*r=reinterpret_cast<r9full::Best*>(out);
  memcpy(r,reinterpret_cast<void*>(prior),n*85*sizeof(*r));
  for(unsigned i=0;i<n;i++)r9full::reference(reinterpret_cast<const uint8_t*>(src),reinterpret_cast<const uint8_t*>(ref),j[i],r+85*i);
  return 0;
 }

 auto src=*static_cast<uint64_t*>(a[0]),ref=*static_cast<uint64_t*>(a[1]),desc=*static_cast<uint64_t*>(a[2]),out=*static_cast<uint64_t*>(a[3]);auto n=*static_cast<unsigned*>(a[4]);
 auto*j=reinterpret_cast<r9me::Search*>(desc);auto*r=reinterpret_cast<r9me::Result*>(out);
 for(unsigned i=0;i<n;i++){r[i]=r9me::reference(reinterpret_cast<const uint8_t*>(src),reinterpret_cast<const uint8_t*>(ref),j[i]);}return 0;
}int cuEventRecord(void*p,void*){*static_cast<unsigned*>(p)=0;return transfer&&transfer_fault!=4?0:999;}int cuEventQuery(void*p){if(owner_gate==1){owner_gate=2;while(owner_gate==2)std::this_thread::yield();return 999;}return transfer&&transfer_fault!=5?((*static_cast<unsigned*>(p))++?0:600):999;}
}

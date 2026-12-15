#include "residual_provider.hpp"
#include <iostream>
#include <numeric>
using namespace r9svt;using namespace hetero;
static void need(bool v,const char*m){if(!v)throw std::logic_error(m);}
template<class F>void reject(F f){bool rejected=false;try{f();}catch(const std::exception&){rejected=true;}need(rejected,"expected rejection");}
int main(){try{
 CudaDriver api;auto live=reinterpret_cast<int(*)()>(dlsym(api.lib,"r9_fake_live"));auto transfer=reinterpret_cast<void(*)(int)>(dlsym(api.lib,"r9_fake_transfer"));
 auto fault=reinterpret_cast<void(*)(int)>(dlsym(api.lib,"r9_fake_transfer_fault"));auto sync_fail=reinterpret_cast<void(*)(int)>(dlsym(api.lib,"r9_fake_sync_fail"));
 need(live&&transfer&&fault&&sync_fail&&dlsym(api.lib,"r9_fake_residual_capable"),"isolated mixed driver required");transfer(1);
 constexpr unsigned cap=3,n=256;auto max=residual_layout(cap,cap*1024,cap,cap,cap);
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=p.admitted[Resource::pinned_bytes]=max.end;p.admitted[Resource::host_bytes]=max.end+65536;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=1;
 std::array<LaneSpec,1>lanes{{{max.end,max.end}}};const char image[]="test PTX";
 std::array<std::array<int16_t,n>,cap>res{};std::array<int16_t,n>scan{};std::iota(scan.begin(),scan.end(),int16_t(0));
 std::array<std::array<TranLow,n>,cap>c{},q{},d{},scratch{};std::array<FuseResult,cap>expected{};
 FuseJob j{};j.txb.n=n;j.txb.tx_size=2;j.txb.shift=av1_get_tx_scale_tab[2];j.txb.sq_size=16;j.fp=1;j.tx_pixels=n;j.eob_th=0;j.eob_fast_th=100;j.update_context=1;
 QuantParams quant{};for(int k=0;k<2;++k){quant.dequant[k]=64;quant.quant_fp[k]=1024;quant.qshift[k]=1024;quant.round[k]=32;quant.round_fp[k]=32;}
 LvMapCoeffCost rate{};LvMapEobCost ec{};std::array<ResidualInput,cap>input{};
 for(unsigned i=0;i<cap;++i){for(unsigned k=0;k<n;++k)res[i][k]=i==0?0:int16_t(i==1?120:-((k%16)*12));
  expected[i]=fuse_residual(j,quant,res[i].data(),16,16,0,c[i].data(),scratch[i].data(),q[i].data(),d[i].data(),scan.data(),&rate,&ec);
  input[i]={{j,quant,c[i],{},{},scan,&rate,&ec},res[i],16,0};
 }
 unsigned success=0,failures=0,retained=0;
 for(unsigned mode=0;mode<3;++mode){
  const char*symbol=mode==2?"r9_fused_residual_cta_quant":mode==1?"r9_fused_residual_cta":"r9_fused_residual";
  std::array<ModuleSpec,1>mods{{{{image,sizeof(image)},{symbol}}}};
  // 0 healthy; 1 upload; 2 kernel; 3 readback; 4 record; 5 query;
  // 6 query plus failed context drain.
  for(int phase=0;phase<=6;++phase){
   fault(0);sync_fail(0);auto s=DeviceSession::open(api,42,p,lanes,{},65536,0,mods);
   auto provider=s->attach<ResidualProvider>(0,[&](LaneView l){return std::make_unique<ResidualProvider>(api,l,s->function(symbol),cap,mode!=0);});
   CreditLedger ledger(p.admitted);unsigned published=0;
   {
    auto work=provider->prepare(1,input,[&](ResidualOutput out){
     need(out.result.size()==cap&&out.c.size()==cap*n&&out.q.size()==cap*n&&out.d.size()==cap*n,"output extent");
     for(unsigned i=0;i<cap;++i){need(std::equal(c[i].begin(),c[i].end(),out.c.begin()+i*n)&&std::equal(q[i].begin(),q[i].end(),out.q.begin()+i*n)&&std::equal(d[i].begin(),d[i].end(),out.d.begin()+i*n)&&!memcmp(&expected[i],&out.result[i],sizeof(FuseResult)),"result");++published;}
    });
    need(!s->close(true),"borrower lifetime");
    MixedQueueOptions options{};options.external_ledger=&ledger;
    if(!phase){auto st=execute_mixed_frontier(ledger.capacity(),std::span(&work,1),false,options);need(st.completed==1&&st.terminal==Credits{}&&published==cap&&provider->idle(),"success");++success;}
    else{
     fault(phase==6?5:phase);sync_fail(phase==6);
     reject([&]{execute_mixed_frontier(ledger.capacity(),std::span(&work,1),false,options);});
     need(!published&&!provider->idle()&&!work.available(),"failed work published/reusable");
     reject([&]{provider->prepare(2,input,[](auto){});});
     ++failures;
    }
   }
   provider.reset();
   if(phase){
    need(!s->close(),"poisoned lane normal close");
    if(phase==6){int before=live();need(before>0&&!s->close(true)&&s->quarantined()&&live()==before,"failed drain freed memory");++retained;sync_fail(0);}
    fault(0);need(s->close(true),"abort cleanup");
   }else need(s->close(),"normal cleanup");
   auto st=s->backing_stats();need(live()==0&&!st.allocated_device&&!st.allocated_pinned,"terminal resources");
  }
 }
 std::cout<<"RESIDUAL_BATCH_FAULT_PASS modes=3 successful_batches="<<success<<" failed_batches="<<failures<<" txb_per_batch="<<cap<<" failed_drain_retained="<<retained<<" terminal_handles="<<live()<<"\n";
 return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

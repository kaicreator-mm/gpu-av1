#pragma once
// B03 initial fused coefficient chain. Uses exact generated SVT RDOQ helpers.
// Native owner supplies post-SATD admission; this version accepts 8-bit,
// no quant matrices, and already-produced transform coefficients only.
#include "rdoq_generated.hpp"
struct QuantParams {int16_t zbin[2],round[2],quant[2],qshift[2],round_fp[2],quant_fp[2],dequant[2];};
struct FuseJob {Txb txb;uint32_t fp,eob_th,eob_fast_th,tx_pixels,update_context;};
struct FuseResult {uint32_t initial_eob,pre_rdoq_eob,perform_rdoq,eob,cul;};
// Independent per-scan-position quantization; the validated scan is a
// permutation, so distinct positions never write the same coefficient.
R9_FN int quantize_position(FuseJob j,const QuantParams&p,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,unsigned i,bool fp){
 int k=scan[i],ac=k!=0,sign=c[k]<0?-1:0,shift=j.txb.shift;
 int64_t a=c[k];if(a<0)a=-a;
 int v=0;
 if(fp){
  if((a<<(1+shift))>=p.dequant[ac]){
   a+=ROUND_POWER_OF_TWO(p.round_fp[ac],shift);if(a>32767)a=32767;
   v=int((a*p.quant_fp[ac])>>(16-shift));
  }
 }else{
  if(a>=ROUND_POWER_OF_TWO(p.zbin[ac],shift)){
   a+=ROUND_POWER_OF_TWO(p.round[ac],shift);if(a>32767)a=32767;
   a*=32;
   v=int(((((a*p.quant[ac])>>16)+a)*p.qshift[ac])>>(21-shift));
  }
 }
 q[k]=(v^sign)-sign;int dv=(v*p.dequant[ac])>>shift;d[k]=(dv^sign)-sign;
 return v?int(i)+1:0;
}
R9_FN uint16_t quantize_no_matrix(FuseJob j,const QuantParams&p,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,bool fp){
 int e=0;for(unsigned i=0;i<j.txb.n;i++){int k=quantize_position(j,p,c,q,d,scan,i,fp);if(k>e)e=k;}return uint16_t(e);
}
R9_FN FuseResult finish_quantized(FuseJob j,const QuantParams&p,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,const LvMapCoeffCost*cost,const LvMapEobCost*ec,FuseResult out,uint16_t e){
 out.pre_rdoq_eob=e;
 if(out.perform_rdoq&&e){j.txb.eob=e;optimize(j.txb,c,q,d,&e,scan,p.dequant,nullptr,cost,ec);}
 out.eob=e;
 if(j.update_context){
  unsigned cul=0;for(unsigned i=0;i<e;i++){int v=q[scan[i]];cul+=v<0?-v:v;if(cul>=63){cul=63;break;}}
  if(q[0]<0)cul|=64;else if(q[0]>0)cul+=128;
  out.cul=cul;
 }
 return out;
}
R9_FN FuseResult fuse(FuseJob j,const QuantParams&p,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,const LvMapCoeffCost*cost,const LvMapEobCost*ec){
 uint16_t e=quantize_no_matrix(j,p,c,q,d,scan,j.fp!=0);
 FuseResult out{e,0,1,0,0};
 if(e){
  unsigned perc=unsigned(e)*100/j.tx_pixels;
  if(perc>=j.eob_th)out.perform_rdoq=0;
  if(out.perform_rdoq&&perc>=j.eob_fast_th)update_coeff_eob_fast(&e,j.txb.shift,p.dequant,scan,c,q,d);
  if(!out.perform_rdoq)e=quantize_no_matrix(j,p,c,q,d,scan,false);
 }
 return finish_quantized(j,p,c,q,d,scan,cost,ec,out,e);
}

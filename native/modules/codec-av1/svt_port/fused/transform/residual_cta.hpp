#pragma once
#include "fused_residual.hpp"
// One warp owns a TXB. A padded shared intermediate permits independent
// column and row butterflies. The native integer rounding is unchanged.
namespace r9tx {
R9_TX_FN void cta_column(const int16_t*res,uint32_t stride,int n,int shape,int x,int32_t*tmp33){
 int in[32],out[32];const int sh=shape==3?2:shape,keep=n>>sh;
 const int bit=n==32?12:13,down=n==4?0:n==8?1:n==16?2:4;
 for(int y=0;y<n;++y)in[y]=int32_t(res[y*stride+x])*4;
 one_d(n,sh,in,out,bit);
 for(int y=0;y<keep;++y)tmp33[y*33+x]=down?int32_t((int64_t(out[y])+(1LL<<(down-1)))>>down):out[y];
}
R9_TX_FN void cta_row(int n,int shape,int y,const int32_t*tmp33,int32_t*c){
 int out[32];const int sh=shape==3?2:shape,keep=n>>sh;
 if(y<keep)one_d(n,sh,tmp33+y*33,out,n>=16?12:13);
 for(int x=0;x<n;++x)c[y*n+x]=(y<keep&&x<keep&&(shape!=3||(x==0&&y==0)))?out[x]:0;
}
#ifndef __CUDACC__
// Stage-order emulation tests the same helpers without claiming GPU timing.
inline void cta_transform_host(const int16_t*res,uint32_t stride,int n,int shape,int32_t*c){
 int32_t tmp33[32*33];
 for(int x=0;x<n;++x)cta_column(res,stride,n,shape,x,tmp33);
 for(int y=0;y<n;++y)cta_row(n,shape,y,tmp33,c);
}
#endif
}

// Preserve native early exit, fast EOB update and full requantization.
// Only independent quantizer positions and max-EOB reduction are parallel.
R9_FN int quantize_lane(FuseJob j,const QuantParams&p,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,unsigned lane,bool fp){
 int e=0;for(unsigned i=lane;i<j.txb.n;i+=32){int k=quantize_position(j,p,c,q,d,scan,i,fp);if(k>e)e=k;}return e;
}
#ifdef __CUDACC__
R9_FN int quantize_warp(FuseJob j,const QuantParams&p,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,unsigned lane,bool fp){
 int e=quantize_lane(j,p,c,q,d,scan,lane,fp);
 for(int off=16;off;off>>=1){int k=__shfl_down_sync(0xffffffffu,e,off);if(lane+off<32&&k>e)e=k;}
 __syncwarp();return __shfl_sync(0xffffffffu,e,0);
}
#else
inline int quantize_warp_host(FuseJob j,const QuantParams&p,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,bool fp){
 int e=0;for(unsigned lane=0;lane<32;++lane){int k=quantize_lane(j,p,c,q,d,scan,lane,fp);if(k>e)e=k;}return e;
}
inline FuseResult fuse_cta_quant_host(FuseJob j,const QuantParams&p,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,const LvMapCoeffCost*cost,const LvMapEobCost*ec){
 uint16_t e=quantize_warp_host(j,p,c,q,d,scan,j.fp!=0);
 FuseResult out{e,0,1,0,0};
 if(e){
  unsigned perc=unsigned(e)*100/j.tx_pixels;
  if(perc>=j.eob_th){out.perform_rdoq=0;e=quantize_warp_host(j,p,c,q,d,scan,false);}
  else if(perc>=j.eob_fast_th)update_coeff_eob_fast(&e,j.txb.shift,p.dequant,scan,c,q,d);
 }
 return finish_quantized(j,p,c,q,d,scan,cost,ec,out,e);
}
#endif

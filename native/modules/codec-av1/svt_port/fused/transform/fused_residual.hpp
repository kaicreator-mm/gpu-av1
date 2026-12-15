#pragma once
// B03 device-resident residual -> square DCT -> quantize/RDOQ/CUL.
// Exact native transform shape and quantization controls supplied by owner.
// Only use when native RDOQ admission is already established (e.g. SATD gate
// disabled). If admission depends on newly generated coefficients, retain
// native decision or separate resident producer/consumer with that decision.
// No prediction-mode selection or inter/intra prediction computation here.
#include "fused_coeff.hpp"
#include "square_dct_generated.hpp"
R9_FN FuseResult fuse_residual(FuseJob j,const QuantParams&p,const int16_t*res,uint32_t stride,int n,int shape,
 TranLow*c,TranLow*scratch,TranLow*q,TranLow*d,const int16_t*scan,const LvMapCoeffCost*cost,const LvMapEobCost*ec){
 r9tx::transform(res,stride,n,shape,c,scratch);
 return fuse(j,p,c,q,d,scan,cost,ec);
}

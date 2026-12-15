#include "fused_residual.hpp"
// Initial conservative one-thread/TXB mapping; provider validates all
// offsets, non-overlap, exact shape and controls, and retains arena ownership.
struct ResidualJob{FuseJob job;uint32_t res_off,res_stride,n,shape,coeff_off,scratch_off,scan_off,quant_index,rate_index,eob_rate_index;};
extern "C" __global__ void r9_fused_residual(const ResidualJob*jobs,uint32_t count,const int16_t*res,TranLow*c,TranLow*scratch,TranLow*q,TranLow*d,const int16_t*scan,const QuantParams*params,const LvMapCoeffCost*cost,const LvMapEobCost*ec,FuseResult*out){
 unsigned i=blockIdx.x*blockDim.x+threadIdx.x;if(i>=count)return;
 ResidualJob j=jobs[i];
 out[i]=fuse_residual(j.job,params[j.quant_index],res+j.res_off,j.res_stride,j.n,j.shape,c+j.coeff_off,scratch+j.scratch_off,q+j.coeff_off,d+j.coeff_off,scan+j.scan_off,cost+j.rate_index,ec+j.eob_rate_index);
}

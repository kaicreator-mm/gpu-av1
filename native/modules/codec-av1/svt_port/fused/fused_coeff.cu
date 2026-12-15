#include "fused_coeff.hpp"
struct Job{FuseJob job;uint32_t coeff_off,scan_off,quant_index,rate_index,eob_rate_index;};
extern "C" __global__ void r9_fused_coeff(const Job*jobs,uint32_t count,const TranLow*c,TranLow*q,TranLow*d,const int16_t*scan,const QuantParams*params,const LvMapCoeffCost*cost,const LvMapEobCost*ec,FuseResult*out){
 unsigned i=blockIdx.x*blockDim.x+threadIdx.x;if(i>=count)return;
 Job j=jobs[i];out[i]=fuse(j.job,params[j.quant_index],c+j.coeff_off,q+j.coeff_off,d+j.coeff_off,scan+j.scan_off,cost+j.rate_index,ec+j.eob_rate_index);
}

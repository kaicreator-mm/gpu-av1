// Initial resident input-to-residual-to-DCT producer; no CPU round trip.
// One thread per small TXB is a correctness baseline, not an optimized mapping.
typedef unsigned char uint8_t;typedef signed char int8_t;typedef short int16_t;typedef unsigned int uint32_t;typedef int int32_t;typedef long long int64_t;typedef int32_t TranLow;
#include "square_dct_generated.hpp"
struct TxJob{uint32_t src_off,pred_off,src_stride,pred_stride,res_off,coeff_off,scratch_off,n,shape;};
extern "C" __global__ void r9_square_dct(const TxJob*jobs,uint32_t count,const uint8_t*src,const uint8_t*pred,int16_t*res,TranLow*coeff,TranLow*scratch){
 unsigned i=blockIdx.x*blockDim.x+threadIdx.x;if(i>=count)return;
 TxJob j=jobs[i];
 r9tx::residual8(src+j.src_off,j.src_stride,pred+j.pred_off,j.pred_stride,j.n,res+j.res_off);
 r9tx::transform(res+j.res_off,j.n,j.n,j.shape,coeff+j.coeff_off,scratch+j.scratch_off);
}

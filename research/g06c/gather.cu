// G06-C01: visible-axis clamped integer gather, not normative AV1 interpolation.
using u32=unsigned int;using u64=unsigned long long;
static_assert(sizeof(int)==4 && sizeof(u64)==8,"ABI");
__device__ int clamp_axis(int x,int n){return x<0?0:x>=n?n-1:x;}
extern "C" __global__ void gather_cta(const unsigned char* planes,const int* desc,u64* output,u32 count){
 u32 i=blockIdx.x;if(i>=count)return;
 const int* d=desc+16*i;
 u32 t=threadIdx.x,sum=0;
 for(int j=int(t);j<d[12]*d[13];j+=int(blockDim.x)){
  int x=j%d[12],y=j/d[12];
  int a=d[0]+clamp_axis(d[9]+y,d[3])*d[1]+clamp_axis(d[8]+x,d[2]);
  int b=d[4]+clamp_axis(d[11]+y,d[7])*d[5]+clamp_axis(d[10]+x,d[6]);
  int v=int(planes[a])-int(planes[b]);sum+=u32(d[14]?v*v:v<0?-v:v);
 }
 for(int k=16;k>0;k>>=1)sum+=__shfl_down_sync(0xffffffffu,sum,k);
 __shared__ u32 warp[4];
 if((t&31)==0)warp[t>>5]=sum;
 __syncthreads();
 if(t==0){output[2*i]=u64(d[15]);output[2*i+1]=u64(warp[0])+warp[1]+warp[2]+warp[3];}
}

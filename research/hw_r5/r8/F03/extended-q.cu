// E01 exact staged square DCT_DCT arithmetic, AV1 release 4f2ff41559ab4ac241d1957a17e1f1c2814e26d2.
// 08.decoding.process.md 4268ff, 4489ff, 4600-4817, 5091-5176; 04 conventions Round2.
// Integer-only. Native comparator and CUDA path share normative stage code; NOT independent oracle.
#ifdef __CUDACC__
#define HD __device__ __forceinline__
#define TAB __device__ __constant__
#else
#define HD inline
#define TAB static constexpr
#endif
using i64=long long;
TAB int COS[65]={4096,4095,4091,4085,4076,4065,4052,4036,4017,3996,3973,3948,3920,3889,3857,3822,3784,3745,3703,3659,3612,3564,3513,3461,3406,3349,3290,3229,3166,3102,3035,2967,2896,2824,2751,2675,2598,2520,2440,2359,2276,2191,2106,2019,1931,1842,1751,1660,1567,1474,1380,1285,1189,1092,995,897,799,700,601,501,401,301,201,101,0};
TAB int DC[256]={4,8,8,9,10,11,12,12,13,14,15,16,17,18,19,19,20,21,22,23,24,25,26,26,27,28,29,30,31,32,32,33,34,35,36,37,38,38,39,40,41,42,43,43,44,45,46,47,48,48,49,50,51,52,53,53,54,55,56,57,57,58,59,60,61,62,62,63,64,65,66,66,67,68,69,70,70,71,72,73,74,74,75,76,77,78,78,79,80,81,81,82,83,84,85,85,87,88,90,92,93,95,96,98,99,101,102,104,105,107,108,110,111,113,114,116,117,118,120,121,123,125,127,129,131,134,136,138,140,142,144,146,148,150,152,154,156,158,161,164,166,169,172,174,177,180,182,185,187,190,192,195,199,202,205,208,211,214,217,220,223,226,230,233,237,240,243,247,250,253,257,261,265,269,272,276,280,284,288,292,296,300,304,309,313,317,322,326,330,335,340,344,349,354,359,364,369,374,379,384,389,395,400,406,411,417,423,429,435,441,447,454,461,467,475,482,489,497,505,513,522,530,539,549,559,569,579,590,602,614,626,640,654,668,684,700,717,736,755,775,796,819,843,869,896,925,955,988,1022,1058,1098,1139,1184,1232,1282,1336};
TAB int AC[256]={4,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80,81,82,83,84,85,86,87,88,89,90,91,92,93,94,95,96,97,98,99,100,101,102,104,106,108,110,112,114,116,118,120,122,124,126,128,130,132,134,136,138,140,142,144,146,148,150,152,155,158,161,164,167,170,173,176,179,182,185,188,191,194,197,200,203,207,211,215,219,223,227,231,235,239,243,247,251,255,260,265,270,275,280,285,290,295,300,305,311,317,323,329,335,341,347,353,359,366,373,380,387,394,401,408,416,424,432,440,448,456,465,474,483,492,501,510,520,530,540,550,560,571,582,593,604,615,627,639,651,663,676,689,702,715,729,743,757,771,786,801,816,832,848,864,881,898,915,933,951,969,988,1007,1026,1046,1066,1087,1108,1129,1151,1173,1196,1219,1243,1267,1292,1317,1343,1369,1396,1423,1451,1479,1508,1537,1567,1597,1628,1660,1692,1725,1759,1793,1828};
constexpr int IN=5123,OUT=9218;
HD int clamp16(i64 v){return v<-32768?-32768:v>32767?32767:int(v);}
HD int round2(i64 v,int s){if(!s)return int(v);i64 a=v+(1LL<<(s-1)),d=1LL<<s;return int(a>=0?a/d:-((-a+d-1)/d));}
HD int brev(int n,int x){int v=0;for(int i=0;i<n;i++){v=(v<<1)|(x&1);x>>=1;}return v;}
HD int co(int x){x&=255;return x<=64?COS[x]:x<=128?-COS[128-x]:x<=192?-COS[x-128]:COS[256-x];}
HD void butterfly(int*t,int a,int b,int angle,int flip,int stage,int op,int&err){
 int c=co(angle),s=co(angle-64),x=round2(i64(t[a])*c-i64(t[b])*s,12),y=round2(i64(t[a])*s+i64(t[b])*c,12);
 if(x<-32768||x>32767){if(!err)err=stage*128+op*2+1;}
 if(y<-32768||y>32767){if(!err)err=stage*128+op*2+2;}
 // Invalid vector is never published. Stop arithmetic via bounded values to avoid overflow.
 t[a]=clamp16(flip?y:x);t[b]=clamp16(flip?x:y);
}
HD void had(int*t,int a,int b,int flip){if(flip){int z=a;a=b;b=z;}int x=t[a],y=t[b];t[a]=clamp16(i64(x)+y);t[b]=clamp16(i64(x)-y);}
HD int transform(int*t,int n){
 int m=1<<n;for(int i=0;i<m;i++){int j=brev(n,i);if(i<j){int z=t[i];t[i]=t[j];t[j]=z;}}
 int e=0;
#define B(a,b,c,f,s,o) butterfly(t,a,b,c,f,s,o,e)
#define H(a,b,f) had(t,a,b,f)
 if(n==6)for(int i=0;i<16;i++)B(32+i,63-i,63-4*brev(4,i),0,2,i);
 if(n>=5)for(int i=0;i<8;i++)B(16+i,31-i,6+(brev(3,7-i)<<3),0,3,i);
 if(n==6)for(int i=0;i<16;i++)H(32+2*i,33+2*i,i&1);
 if(n>=4)for(int i=0;i<4;i++)B(8+i,15-i,12+(brev(2,3-i)<<4),0,5,i);
 if(n>=5)for(int i=0;i<8;i++)H(16+2*i,17+2*i,i&1);
 if(n==6)for(int i=0;i<4;i++)for(int j=0;j<2;j++)B(62-4*i-j,33+4*i+j,60-16*brev(2,i)+64*j,1,7,i*2+j);
 if(n>=3)for(int i=0;i<2;i++)B(4+i,7-i,56-32*i,0,8,i);
 if(n>=4)for(int i=0;i<4;i++)H(8+2*i,9+2*i,i&1);
 if(n>=5)for(int i=0;i<2;i++)for(int j=0;j<2;j++)B(30-4*i-j,17+4*i+j,24+(j<<6)+((1-i)<<5),1,10,i*2+j);
 if(n==6)for(int i=0;i<8;i++)for(int j=0;j<2;j++)H(32+4*i+j,35+4*i-j,i&1);
 for(int i=0;i<2;i++)B(2*i,2*i+1,32+16*i,1-i,12,i);
 if(n>=3)for(int i=0;i<2;i++)H(4+2*i,5+2*i,i);
 if(n>=4)for(int i=0;i<2;i++)B(14-i,9+i,48+64*i,1,14,i);
 if(n>=5)for(int i=0;i<4;i++)for(int j=0;j<2;j++)H(16+4*i+j,19+4*i-j,i&1);
 if(n==6)for(int i=0;i<2;i++)for(int j=0;j<4;j++)B(61-8*i-j,34+8*i+j,56-i*32+(j>>1)*64,1,16,i*4+j);
 for(int i=0;i<2;i++)H(i,3-i,0);
 if(n>=3)B(6,5,32,1,18,0);
 if(n>=4)for(int i=0;i<2;i++)for(int j=0;j<2;j++)H(8+4*i+j,11+4*i-j,i);
 if(n>=5)for(int i=0;i<4;i++)B(29-i,18+i,48+(i>>1)*64,1,20,i);
 if(n==6)for(int i=0;i<4;i++)for(int j=0;j<4;j++)H(32+8*i+j,39+8*i-j,i&1);
 if(n>=3)for(int i=0;i<4;i++)H(i,7-i,0);
 if(n>=4)for(int i=0;i<2;i++)B(13-i,10+i,32,1,23,i);
 if(n>=5)for(int i=0;i<2;i++)for(int j=0;j<4;j++)H(16+8*i+j,23+8*i-j,i);
 if(n==6)for(int i=0;i<8;i++)B(59-i,36+i,i<4?48:112,1,25,i);
 if(n>=4)for(int i=0;i<8;i++)H(i,15-i,0);
 if(n>=5)for(int i=0;i<4;i++)B(27-i,20+i,32,1,27,i);
 if(n==6)for(int i=0;i<8;i++){H(32+i,47-i,0);H(48+i,63-i,1);}
 if(n>=5)for(int i=0;i<16;i++)H(i,31-i,0);
 if(n==6)for(int i=0;i<8;i++)B(55-i,40+i,32,1,30,i);
 if(n==6)for(int i=0;i<32;i++)H(i,63-i,0);
#undef B
#undef H
 return e;
}
HD int dq(int q,int qi,int size,int pos){i64 p=i64(q)*(pos?AC[qi]:DC[qi]);i64 a=(p<0?-p:p)&0xffffffLL;return clamp16((p<0?-1:1)*(a/(size==64?4:size==32?2:1)));}
HD int lg(int n){int x=0;while(n>1){n>>=1;x++;}return x;}
HD int rowshift(int n){return n==4?0:n==8?1:2;}
HD int pixel(int p,int r){int z=p+r;return z<0?0:z>255?255:z;}
#ifdef __CUDACC__
extern "C" __global__ void inverse_blocks(const int*in,int*out,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;int t=threadIdx.x;const int*a=in+b*IN;int*o=out+b*OUT;
 int size=a[0],qi=a[1],n=lg(size),tw=size<32?size:32;
 __shared__ int matrix[4096],errors[64],failure;
 int local[64];int e=0;
 if(t==0){o[0]=a[2];o[1]=0;failure=0;}
 if(t<size){
  for(int j=0;j<size;j++){int p=t*tw+j;int v=t<tw&&j<tw?dq(a[3+p],qi,size,p):0;local[j]=v;if(t<tw&&j<tw)o[2+p]=v;}
  e=transform(local,n);errors[t]=e?1+t*4096+e:0;
  for(int j=0;j<size;j++)matrix[t*size+j]=clamp16(round2(local[j],rowshift(size)));
 }
 __syncthreads();
 if(t==0){for(int i=0;i<size;i++)if(errors[i]){failure=errors[i];break;}o[1]=failure;}
 __syncthreads();if(failure)return;
 if(t<size){for(int i=0;i<size;i++)local[i]=matrix[i*size+t];e=transform(local,n);errors[t]=e?1+64*4096+t*4096+e:0;
  for(int i=0;i<size;i++){int z=round2(local[i],4),p=i*size+t;o[1026+p]=z;o[5122+p]=pixel(a[1027+p],z);}
 }
 __syncthreads();if(t==0){for(int i=0;i<size;i++)if(errors[i]){o[1]=errors[i];break;}}
}
#else
#include <omp.h>
#include <sched.h>
// Shared exact block implementation; execution policy is independent.
static void inverse_one(const int*in,int*out,unsigned b){
 const int*a=in+b*IN;int*o=out+b*OUT;int size=a[0],qi=a[1],n=lg(size),tw=size<32?size:32;
 int m[4096],v[64];o[0]=a[2];o[1]=0;
 for(int i=0;i<size;i++){for(int j=0;j<size;j++){int p=i*tw+j;v[j]=i<tw&&j<tw?dq(a[3+p],qi,size,p):0;if(i<tw&&j<tw)o[2+p]=v[j];}
 int e=transform(v,n);if(e){o[1]=1+i*4096+e;break;}for(int j=0;j<size;j++)m[i*size+j]=clamp16(round2(v[j],rowshift(size)));}
 if(o[1])return;
 for(int j=0;j<size;j++){for(int i=0;i<size;i++)v[i]=m[i*size+j];int e=transform(v,n);if(e){o[1]=1+64*4096+j*4096+e;break;}for(int i=0;i<size;i++){int z=round2(v[i],4),p=i*size+j;o[1026+p]=z;o[5122+p]=pixel(a[1027+p],z);}}
}
extern "C" int inverse_native_on_cpu(const int*in,int*out,unsigned count,int cpu){
 if(!count||count>2||cpu<0||sched_getcpu()!=cpu)return 1;
 for(unsigned b=0;b<count;b++)inverse_one(in,out,b);
 return sched_getcpu()!=cpu;
}
extern "C" int inverse_native(const int*in,int*out,unsigned count,int threads){
 if(!count||count>128||threads<1||threads>16)return 1;
 int bad=0;omp_set_dynamic(0);
 #pragma omp parallel num_threads(threads) reduction(|:bad)
 {
 if(omp_get_num_threads()!=threads||sched_getcpu()!=omp_get_thread_num())bad|=1;
 #pragma omp for schedule(static)
 for(unsigned b=0;b<count;b++){
 inverse_one(in,out,b);
 }
 }
 return bad;
}
#endif

#pragma once
namespace gav1 {
// Lossless fixed-width wire shared by host and NVRTC.
struct CompactInverseInput { int size,qindex,identity; short coeff[1024]; unsigned char prediction[4096]; };
struct CompactInverseOutput { int identity,status; short dequant[1024],residual[4096]; unsigned char recon[4096]; };
// Offsets refer to the admitted immutable input version.
struct SharedInverseInput { int size,qindex,identity; unsigned coeff_offset,prediction_offset; };
static_assert(sizeof(SharedInverseInput)==20);
struct ResidentInverseInput {int size,qindex,identity;unsigned coeff_offset,reference_offset,stride;};
static_assert(sizeof(ResidentInverseInput)==24);
struct ProjectedInverseOutput { int identity,status; unsigned char recon[4096]; };
static_assert(sizeof(ProjectedInverseOutput)==4104);
static_assert(sizeof(int)==4 && sizeof(short)==2 && sizeof(unsigned char)==1);
static_assert(sizeof(CompactInverseInput)==6156 && sizeof(CompactInverseOutput)==14344);
}

// Compiled after the pinned inverse.cu arithmetic and compact wire header.
#ifdef __CUDACC__
extern "C" __global__ void inverse_blocks_compact(const gav1::CompactInverseInput* in,gav1::CompactInverseOutput* out,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;int t=threadIdx.x;const auto& a=in[b];auto& o=out[b];
 int size=a.size,qi=a.qindex,n=lg(size),tw=size<32?size:32;
 __shared__ int matrix[4096],errors[64],failure;
 int local[64];int e=0;
 if(t==0){o.identity=a.identity;o.status=0;failure=0;}
 if(t<size){
  for(int j=0;j<size;j++){int p=t*tw+j;int v=t<tw&&j<tw?dq(a.coeff[p],qi,size,p):0;local[j]=v;if(t<tw&&j<tw)o.dequant[p]=short(v);}
  e=transform(local,n);errors[t]=e?1+t*4096+e:0;
  for(int j=0;j<size;j++)matrix[t*size+j]=clamp16(round2(local[j],rowshift(size)));
 }
 __syncthreads();
 if(t==0){for(int i=0;i<size;i++)if(errors[i]){failure=errors[i];break;}o.status=failure;}
 __syncthreads();if(failure)return;
 // Transform bounds values to int16 before round2; pixel clamps to uint8.
 if(t<size){for(int i=0;i<size;i++)local[i]=matrix[i*size+t];e=transform(local,n);errors[t]=e?1+64*4096+t*4096+e:0;
  for(int i=0;i<size;i++){int z=round2(local[i],4),p=i*size+t;o.residual[p]=short(z);o.recon[p]=static_cast<unsigned char>(pixel(a.prediction[p],z));}
 }
 __syncthreads();if(t==0){for(int i=0;i<size;i++)if(errors[i]){o.status=errors[i];break;}}
}
#endif

// Device-local validation and projection: full intermediate never leaves GPU.
#ifdef __CUDACC__
extern "C" __global__ void inverse_project(const gav1::CompactInverseInput* input,const gav1::CompactInverseOutput* full,gav1::ProjectedInverseOutput* output,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;const auto& a=input[b];const auto& f=full[b];auto& o=output[b];
 __shared__ int bad;unsigned t=threadIdx.x;
 if(t==0){bad=f.identity!=a.identity||f.status<0;o.identity=f.identity;o.status=f.status;}
 __syncthreads();
 if(f.status==0){for(int p=int(t);p<a.size*a.size;p+=blockDim.x){int z=f.residual[p],r=f.recon[p];if(z < -16384||z > 16383||r!=pixel(a.prediction[p],z))atomicExch(&bad,1);o.recon[p]=f.recon[p];}}
 __syncthreads();if(t==0&&bad)o.status=-1;
}
#endif

// SM70 specialized fused inverse and narrow projection. The row stage
// is exactly int16 after clamp; use a transposed padded shared matrix.
// The shape branch is uniform across the CTA. No full global intermediate.
#ifdef __CUDACC__
template<int N,int L,class Input> __device__ __forceinline__ void sm70_inverse_fused_body(const Input& a,gav1::ProjectedInverseOutput& o,short* matrix,int* errors,int* failure){
 const int t=threadIdx.x;constexpr int TW=N<32?N:32;
 int values[N];int e=0;
 if(t==0){o.identity=a.identity;o.status=0;*failure=0;}
 if(t<N){
  #pragma unroll
  for(int j=0;j<N;++j)values[j]=t<TW&&j<TW?dq(a.coeff[t*TW+j],a.qindex,N,t*TW+j):0;
  e=transform(values,L);errors[t]=e?1+t*4096+e:0;
  #pragma unroll
  for(int j=0;j<N;++j)matrix[j*65+t]=static_cast<short>(clamp16(round2(values[j],2)));
 }
 __syncthreads();
 if(t==0){for(int i=0;i<N;++i)if(errors[i]){*failure=errors[i];break;}o.status=*failure;}
 __syncthreads();if(*failure)return;
 if(t<N){
  #pragma unroll
  for(int j=0;j<N;++j)values[j]=matrix[t*65+j];
  e=transform(values,L);errors[t]=e?1+64*4096+t*4096+e:0;
  #pragma unroll
  for(int i=0;i<N;++i){
   int z=round2(values[i],4),p=i*N+t;
   // PTX signed clamp, exact integer semantics. This is inline PTX,
   // not a hand-written SASS binary.
   int x=int(a.prediction[p])+z;
   asm("max.s32 %0, %1, 0;\n\tmin.s32 %0, %0, 255;" : "=r"(x) : "r"(x));
   o.recon[p]=static_cast<unsigned char>(x);
  }
 }
 __syncthreads();if(t==0){for(int i=0;i<N;++i)if(errors[i]){o.status=errors[i];break;}}
}
extern "C" __global__ void inverse_sm70_fused(const gav1::CompactInverseInput* in,gav1::ProjectedInverseOutput* out,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;const auto& a=in[b];auto& o=out[b];
 __shared__ short matrix[64*65];__shared__ int errors[64],failure;
 if(a.size==16)sm70_inverse_fused_body<16,4>(a,o,matrix,errors,&failure);
 else if(a.size==32)sm70_inverse_fused_body<32,5>(a,o,matrix,errors,&failure);
 else if(a.size==64)sm70_inverse_fused_body<64,6>(a,o,matrix,errors,&failure);
 else if(threadIdx.x==0){o.identity=a.identity;o.status=-1;}
}
#endif

// Same integer arithmetic, immutable byte offsets, shared prediction storage.
#ifdef __CUDACC__
struct SharedInverseView { int size,qindex,identity;const short* coeff;const unsigned char* prediction; };
extern "C" __global__ void inverse_sm70_shared(const unsigned char* wire,gav1::ProjectedInverseOutput* out,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;
 const auto& h=reinterpret_cast<const gav1::SharedInverseInput*>(wire)[b];
 SharedInverseView a{h.size,h.qindex,h.identity,reinterpret_cast<const short*>(wire+h.coeff_offset),wire+h.prediction_offset};
 auto& o=out[b];__shared__ short matrix[64*65];__shared__ int errors[64],failure;
 if(a.size==16)sm70_inverse_fused_body<16,4>(a,o,matrix,errors,&failure);
 else if(a.size==32)sm70_inverse_fused_body<32,5>(a,o,matrix,errors,&failure);
 else if(a.size==64)sm70_inverse_fused_body<64,6>(a,o,matrix,errors,&failure);
 else if(threadIdx.x==0){o.identity=a.identity;o.status=-1;}
}
#endif

#ifdef __CUDACC__
struct ResidentPrediction {
 const unsigned char* base;unsigned size,stride;
 __device__ __forceinline__ unsigned char operator[](unsigned i)const{return base[(i/size)*stride+i%size];}
};
struct ResidentInverseView {int size,qindex,identity;const short* coeff;ResidentPrediction prediction;};
extern "C" __global__ void inverse_sm70_reference(const unsigned char* wire,gav1::ProjectedInverseOutput* out,unsigned count,const unsigned char* reference){
 unsigned b=blockIdx.x;if(b>=count)return;const auto& h=reinterpret_cast<const gav1::ResidentInverseInput*>(wire)[b];
 ResidentInverseView a{h.size,h.qindex,h.identity,reinterpret_cast<const short*>(wire+h.coeff_offset),{reference+h.reference_offset,unsigned(h.size),h.stride}};
 auto& o=out[b];__shared__ short matrix[64*65];__shared__ int errors[64],failure;
 if(a.size==16)sm70_inverse_fused_body<16,4>(a,o,matrix,errors,&failure);
 else if(a.size==32)sm70_inverse_fused_body<32,5>(a,o,matrix,errors,&failure);
 else if(a.size==64)sm70_inverse_fused_body<64,6>(a,o,matrix,errors,&failure);
 else if(threadIdx.x==0){o.identity=a.identity;o.status=-1;}
}
#endif

// Adapted from research/g06i/batch/residual.cu (propose) and
// research/g06g/native/analysis.cpp (choose_inter/project_ac).
// Read two immutable resident plane pools using owner-declared offsets.
// Each CTA prepares one mandatory numeric region, no entropy/RD state.
struct Region { unsigned origin,stride,n,id; };
struct AnchorResult { int id,status,q,sse,ac[15]; unsigned char recon[4096]; };
static_assert(sizeof(Region)==16 && sizeof(AnchorResult)==4172);
// Host ABI: gav1/fused_numeric_dispatch.hpp. Each route is CTA-uniform.
// Original region IDs and original output offsets are preserved.
struct FusedNumericJob {
 unsigned long long source,reference,regions,anchors,recon,meta,summary,output;
 unsigned long long source_bytes,reference_bytes;
 unsigned count,reserved;
};
struct FusedNumericBlock {unsigned job,local;};
static_assert(sizeof(FusedNumericJob)==88&&sizeof(FusedNumericBlock)==8);

__device__ __forceinline__ int px(int x){return max(0,min(255,x));}
__device__ __forceinline__ long long ratio(long long a,long long b){return a>=0?(a+b/2)/b:-((-a+b/2)/b);}
__device__ long long sum128(long long v,long long* s){
 int t=threadIdx.x;s[t]=v;__syncthreads();
 for(int k=64;k;k>>=1){if(t<k)s[t]+=s[t+k];__syncthreads();}
 long long z=s[0];__syncthreads();return z;
}
__device__ __forceinline__ void prepare_regions_sm70_body(unsigned block,const unsigned char* source,const unsigned char* reference,
 const Region* regions,const int* tables,const int* bases,const long long* norms,AnchorResult* output,unsigned count){
 unsigned id=block;if(id>=count)return;
 const auto d=regions[id];auto& out=output[id];
 int t=threadIdx.x,n=d.n,nn=n*n,shape=n==16?0:n==32?1:2;
 if(n!=16&&n!=32&&n!=64){if(t==0){out.id=d.id;out.status=1;}return;}
 const int* table=tables+shape*4095;const int length=table[0];const int* levels=table+1;
 const int* basis=bases+(shape==0?0:shape==1?15*256:15*(256+1024));
 const long long* norm=norms+shape*15;
 __shared__ long long tmp[128];
 __shared__ int residual[4096],j,bestq,bestr,besterr,q;
 long long diff=0;
 for(int i=t;i<nn;i+=128){unsigned a=d.origin+(i/n)*d.stride+i%n;diff+=int(source[a])-int(reference[a]);}
 long long total=sum128(diff,tmp);
 if(t==0){
  int lo=0,hi=length;
  while(lo<hi){int mid=(lo+hi)/2;if((long long)levels[2*mid]*nn<total)lo=mid+1;else hi=mid;}
  j=lo;besterr=2147483647;bestq=0;bestr=0;
 }
 __syncthreads();
 for(int k=0;k<6;++k){
  int idx=max(0,j-2)+k;bool use=k==5||idx<min(length,j+3);
  int r=k==5||!use?0:levels[2*idx],v=k==5||!use?0:levels[2*idx+1];
  long long e=0;
  for(int i=t;i<nn;i+=128){unsigned a=d.origin+(i/n)*d.stride+i%n;int z=int(source[a])-px(int(reference[a])+r);e+=z*z;}
  int s=int(sum128(e,tmp));
  if(t==0&&use&&(s<besterr||(s==besterr&&(abs(v)<abs(bestq)||(abs(v)==abs(bestq)&&(v<bestq||(v==bestq&&r<bestr))))))){besterr=s;bestq=v;bestr=r;}
  __syncthreads();
 }
 if(t==0){out.id=d.id;out.status=0;out.q=bestq;out.sse=besterr;}
 for(int i=t;i<nn;i+=128){unsigned a=d.origin+(i/n)*d.stride+i%n;int v=px(int(reference[a])+bestr);out.recon[i]=v;residual[i]=int(source[a])-v;}
 __syncthreads();
 for(int k=0;k<15;++k){
  long long dot=0;for(int i=t;i<nn;i+=128)dot+=(long long)residual[i]*basis[k*nn+i];
  long long val=sum128(dot,tmp);
  if(t==0){long long v=ratio(32*val,norm[k]);q=int(v<-63?-63:v>63?63:v);out.ac[k]=q;}
  __syncthreads();
  if(q)for(int i=t;i<nn;i+=128)residual[i]-=int(ratio((long long)q*basis[k*nn+i],32));
  __syncthreads();
 }
}
extern "C" __global__ void prepare_regions_sm70(const unsigned char* source,const unsigned char* reference,
 const Region* regions,const int* tables,const int* bases,const long long* norms,AnchorResult* output,unsigned count){prepare_regions_sm70_body(blockIdx.x,source,reference,regions,tables,bases,norms,output,count);}
extern "C" __global__ void fused_prepare_regions_sm70(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,const int* tables,const int* bases,const long long* norms,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;const auto route=blocks[b];const auto j=jobs[route.job];
 prepare_regions_sm70_body(route.local,reinterpret_cast<const unsigned char*>(j.source),reinterpret_cast<const unsigned char*>(j.reference),
 reinterpret_cast<const Region*>(j.regions),tables,bases,norms,reinterpret_cast<AnchorResult*>(j.anchors),j.count);
}


// SM70 alternative: independent, four-warp FP32 projection on the DC
// residual rather than fifteen serial residual updates. This is a new
// encoder search policy, NOT an exact replacement or a Tensor Core claim.
// The downstream selected reconstruction remains the exact integer chain.
__device__ __forceinline__ void prepare_regions_parallel_sm70_body(unsigned block,const unsigned char* source,const unsigned char* reference,
 const Region* regions,const int* tables,const int* bases,const long long* norms,AnchorResult* output,unsigned count){
 unsigned id=block;if(id>=count)return;
 const auto d=regions[id];auto& out=output[id];
 int t=threadIdx.x,n=d.n,nn=n*n,shape=n==16?0:n==32?1:2;
 if(n!=16&&n!=32&&n!=64){if(t==0){out.id=d.id;out.status=1;}return;}
 const int* table=tables+shape*4095;const int length=table[0];const int* levels=table+1;
 const int* basis=bases+(shape==0?0:shape==1?15*256:15*(256+1024));
 const long long* norm=norms+shape*15;
 __shared__ long long tmp[128];
 __shared__ short residual[4096];
 __shared__ int j,bestq,bestr,besterr;
 long long diff=0;
 for(int i=t;i<nn;i+=128){unsigned a=d.origin+(i/n)*d.stride+i%n;diff+=int(source[a])-int(reference[a]);}
 long long total=sum128(diff,tmp);
 if(t==0){
  int lo=0,hi=length;
  while(lo<hi){int mid=(lo+hi)/2;if((long long)levels[2*mid]*nn<total)lo=mid+1;else hi=mid;}
  j=lo;besterr=2147483647;bestq=0;bestr=0;
 }
 __syncthreads();
 for(int k=0;k<6;++k){
  int idx=max(0,j-2)+k;bool use=k==5||idx<min(length,j+3);
  int r=k==5||!use?0:levels[2*idx],v=k==5||!use?0:levels[2*idx+1];
  long long e=0;
  for(int i=t;i<nn;i+=128){unsigned a=d.origin+(i/n)*d.stride+i%n;int z=int(source[a])-px(int(reference[a])+r);e+=z*z;}
  int s=int(sum128(e,tmp));
  if(t==0&&use&&(s<besterr||(s==besterr&&(abs(v)<abs(bestq)||(abs(v)==abs(bestq)&&(v<bestq||(v==bestq&&r<bestr))))))){besterr=s;bestq=v;bestr=r;}
  __syncthreads();
 }
 if(t==0){out.id=d.id;out.status=0;out.q=bestq;out.sse=besterr;}
 for(int i=t;i<nn;i+=128){unsigned a=d.origin+(i/n)*d.stride+i%n;int v=px(int(reference[a])+bestr);out.recon[i]=v;residual[i]=short(int(source[a])-v);}
 __syncthreads();
 // Zero distortion needs no AC search. Otherwise one warp handles an
 // independent basis projection, using coalesced basis loads and shuffles.
 const int lane=t&31,warp=t>>5;
 for(int k=warp;k<15;k+=4){
  float dot=0;
  if(besterr)for(int i=lane;i<nn;i+=32)dot+=float(residual[i])*float(basis[k*nn+i]);
  for(int shift=16;shift;shift>>=1)dot+=__shfl_down_sync(0xffffffffu,dot,shift);
  if(!lane){
   const float v=32.0f*dot/float(norm[k]);
   int q=int(floorf(fabsf(v)+0.5f));if(v<0)q=-q;
   out.ac[k]=max(-63,min(63,q));
  }
 }
}
extern "C" __global__ void prepare_regions_parallel_sm70(const unsigned char* source,const unsigned char* reference,
 const Region* regions,const int* tables,const int* bases,const long long* norms,AnchorResult* output,unsigned count){prepare_regions_parallel_sm70_body(blockIdx.x,source,reference,regions,tables,bases,norms,output,count);}
extern "C" __global__ void fused_prepare_regions_parallel_sm70(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,const int* tables,const int* bases,const long long* norms,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;const auto route=blocks[b];const auto j=jobs[route.job];
 prepare_regions_parallel_sm70_body(route.local,reinterpret_cast<const unsigned char*>(j.source),reinterpret_cast<const unsigned char*>(j.reference),
 reinterpret_cast<const Region*>(j.regions),tables,bases,norms,reinterpret_cast<AnchorResult*>(j.anchors),j.count);
}


// Independent intra analysis. Fixed Q208 tables cover [-255,255] with
// maximum gaps 4/2/1. A best clipped integer DC pixel therefore lies
// within half a gap of the source mean; all such pixels are projected.
__device__ __forceinline__ void intra_anchor_analysis_sm70_body(unsigned block,const unsigned char* source,const Region* regions,
 const int* bases,const long long* norms,int* output,unsigned count){
 unsigned id=block;if(id>=count)return;const auto d=regions[id];int* out=output+81*id;
 int t=threadIdx.x,n=d.n,nn=n*n,shape=n==16?0:n==32?1:2;
 if(n!=16&&n!=32&&n!=64){if(!t){out[0]=id;out[1]=1;}return;}
 const int* basis=bases+(shape==0?0:shape==1?15*256:15*(256+1024));
 const long long* norm=norms+shape*15;
 __shared__ long long tmp[128];__shared__ int residual[4096],lo,hi,q;
 int sum=0,ss=0;
 for(int i=t;i<nn;i+=128){int x=source[d.origin+i/n*d.stride+i%n];sum+=x;ss+=x*x;}
 int s=int(sum128(sum,tmp)),s2=int(sum128(ss,tmp)),gap=4>>shape;
 if(!t){lo=max(0,(max(0,2*s-gap*nn)+2*nn-1)/(2*nn));hi=min(255,(2*s+gap*nn)/(2*nn));
  out[0]=id;out[1]=lo>hi||hi-lo>=5;out[2]=s;out[3]=s2;out[4]=lo;out[5]=hi-lo+1;}
 __syncthreads();
 if(lo>hi||hi-lo>=5)return;
 for(int p=lo;p<=hi;++p){
  for(int i=t;i<nn;i+=128)residual[i]=int(source[d.origin+i/n*d.stride+i%n])-p;
  __syncthreads();
  for(int k=0;k<15;++k){
   long long dot=0;for(int i=t;i<nn;i+=128)dot+=(long long)residual[i]*basis[k*nn+i];
   long long v=sum128(dot,tmp);
   if(!t){long long x=ratio(32*v,norm[k]);q=int(x<-63?-63:x>63?63:x);out[6+(p-lo)*15+k]=q;}
   __syncthreads();
   if(q)for(int i=t;i<nn;i+=128)residual[i]-=int(ratio((long long)q*basis[k*nn+i],32));
   __syncthreads();
  }
 }
}
extern "C" __global__ void intra_anchor_analysis_sm70(const unsigned char* source,const Region* regions,
 const int* bases,const long long* norms,int* output,unsigned count){intra_anchor_analysis_sm70_body(blockIdx.x,source,regions,bases,norms,output,count);}
extern "C" __global__ void fused_intra_anchor_analysis_sm70(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,const int* bases,const long long* norms,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;const auto route=blocks[b];const auto j=jobs[route.job];
 intra_anchor_analysis_sm70_body(route.local,reinterpret_cast<const unsigned char*>(j.source),reinterpret_cast<const Region*>(j.regions),bases,norms,reinterpret_cast<int*>(j.output),j.count);
}


// Concatenate after exact inverse.cu, compact wire, compact_inverse.cu,
// and resident-prepare-sm70.cu. GPU-only edge: AnchorResult -> sparse inverse.
__device__ __constant__ int chain_scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
struct ChainCandidate {int active,status,sse,accepted;};
struct ChainSummary {int id,status,q,sse,ac[15],zero_sse,zero_needed;ChainCandidate choices[2];};
static_assert(sizeof(ChainSummary)==116);
__device__ __forceinline__ void chain_inverse_body(unsigned block,const unsigned char* source,const unsigned char* reference,
 const Region* regions,const AnchorResult* anchors,gav1::ProjectedInverseOutput* recon,ChainCandidate* meta,unsigned count,int qindex=208){
 unsigned b=block,i=b/2,lane=b%2,t=threadIdx.x;if(i>=count)return;
 const auto d=regions[i];const auto& a=anchors[i];auto& o=recon[b];auto& m=meta[b];
 int n=d.n,tw=min(n,32),nn=n*n;
 __shared__ short coeff[1024],matrix[64*65];
 __shared__ int errors[64],failure,active;
 if(t==0){
  bool sh=false,fu=false,different=false;
  for(int k=0;k<15;k++){fu|=a.ac[k]!=0;if(k<4)sh|=a.ac[k]!=0;else different|=a.ac[k]!=0;}
  active=a.status==0&&(lane?fu&&different:sh);
  m={active,0,-1,0};o.identity=d.id;o.status=0;
 }
 __syncthreads();if(!active)return;
 for(int j=t;j<tw*tw;j+=64)coeff[j]=0;
 __syncthreads();
 if(t<16){int q=t==0?a.q:(!lane&&t>=5?0:a.ac[t-1]);int pos=chain_scan[t];coeff[pos/32*tw+pos%32]=short(q);}
 __syncthreads();
 ResidentInverseView view{n,qindex,int(d.id),coeff,{reference+d.origin,unsigned(n),d.stride}};
 if(n==16)sm70_inverse_fused_body<16,4>(view,o,matrix,errors,&failure);
 else if(n==32)sm70_inverse_fused_body<32,5>(view,o,matrix,errors,&failure);
 else if(n==64)sm70_inverse_fused_body<64,6>(view,o,matrix,errors,&failure);
 else if(t==0)o.status=-1;
 __syncthreads();
 if(t==0)m.status=o.status;
 if(o.status)return;
 int s=0;for(int j=t;j<nn;j+=64){int z=int(source[d.origin+(j/n)*d.stride+j%n])-o.recon[j];s+=z*z;}
 errors[t]=s;__syncthreads();
 for(int k=32;k;k>>=1){if(t<k)errors[t]+=errors[t+k];__syncthreads();}
 if(t==0){m.sse=errors[0];m.accepted=m.sse<=a.sse;}
}
extern "C" __global__ void chain_inverse(const unsigned char* source,const unsigned char* reference,
 const Region* regions,const AnchorResult* anchors,gav1::ProjectedInverseOutput* recon,ChainCandidate* meta,unsigned count){chain_inverse_body(blockIdx.x,source,reference,regions,anchors,recon,meta,count);}
extern "C" __global__ void fused_chain_inverse(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count){
 const unsigned b=blockIdx.x;if(b/2>=count)return;const auto route=blocks[b/2];const auto j=jobs[route.job];
 chain_inverse_body(2*route.local+b%2,reinterpret_cast<const unsigned char*>(j.source),reinterpret_cast<const unsigned char*>(j.reference),
 reinterpret_cast<const Region*>(j.regions),reinterpret_cast<const AnchorResult*>(j.anchors),reinterpret_cast<gav1::ProjectedInverseOutput*>(j.recon),reinterpret_cast<ChainCandidate*>(j.meta),j.count);
}
extern "C" __global__ void fused_chain_inverse_q(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count,unsigned qindex){
 const unsigned b=blockIdx.x;if(b/2>=count)return;const auto route=blocks[b/2];const auto j=jobs[route.job];
 chain_inverse_body(2*route.local+b%2,reinterpret_cast<const unsigned char*>(j.source),reinterpret_cast<const unsigned char*>(j.reference),
 reinterpret_cast<const Region*>(j.regions),reinterpret_cast<const AnchorResult*>(j.anchors),reinterpret_cast<gav1::ProjectedInverseOutput*>(j.recon),reinterpret_cast<ChainCandidate*>(j.meta),j.count,int(qindex));
}

__device__ __forceinline__ void chain_publish_body(unsigned block,const unsigned char* source,const unsigned char* reference,
 const Region* regions,const AnchorResult* anchors,const ChainCandidate* meta,ChainSummary* out,unsigned count){
 unsigned i=block,t=threadIdx.x;if(i>=count)return;
 const auto d=regions[i];const auto& a=anchors[i];auto& o=out[i];
 __shared__ long long tmp[128];
 long long z=0;for(int j=t;j<int(d.n*d.n);j+=128){unsigned x=d.origin+j/d.n*d.stride+j%d.n;int diff=int(source[x])-reference[x];z+=diff*diff;}
 int zero=int(sum128(z,tmp));
 if(t==0){o.id=a.id;o.status=a.status;o.q=a.q;o.sse=a.sse;for(int k=0;k<15;k++)o.ac[k]=a.ac[k];o.zero_sse=zero;o.zero_needed=a.q!=0;o.choices[0]=meta[2*i];o.choices[1]=meta[2*i+1];}
}
extern "C" __global__ void chain_publish(const unsigned char* source,const unsigned char* reference,
 const Region* regions,const AnchorResult* anchors,const ChainCandidate* meta,ChainSummary* out,unsigned count){chain_publish_body(blockIdx.x,source,reference,regions,anchors,meta,out,count);}
extern "C" __global__ void fused_chain_publish(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;const auto route=blocks[b];const auto j=jobs[route.job];
 chain_publish_body(route.local,reinterpret_cast<const unsigned char*>(j.source),reinterpret_cast<const unsigned char*>(j.reference),
 reinterpret_cast<const Region*>(j.regions),reinterpret_cast<const AnchorResult*>(j.anchors),reinterpret_cast<const ChainCandidate*>(j.meta),reinterpret_cast<ChainSummary*>(j.summary),j.count);
}


// Shape-bounded RD-ready record. Empty lane slots are zeroed by the
// provider; only eligible pixels are written. No intermediate D2H.
__device__ __forceinline__ void chain_rd_pack_body(unsigned block,const unsigned char* reference,const Region* regions,
 const AnchorResult* anchors,const gav1::ProjectedInverseOutput* recon,const ChainSummary* summary,
 unsigned char* output,unsigned count){
 unsigned i=block,t=threadIdx.x;if(i>=count)return;
 const auto d=regions[i];const auto& a=anchors[i];const auto& m=summary[i];unsigned nn=d.n*d.n;
 const unsigned* offsets=reinterpret_cast<const unsigned*>(regions+count);
 unsigned char* dst=output+offsets[i];auto* header=reinterpret_cast<int*>(dst);
 if(t<29)header[t]=reinterpret_cast<const int*>(&m)[t];
 dst+=116;
 for(unsigned j=t;j<nn;j+=128){
  dst[j]=a.recon[j];
  if(m.choices[0].accepted)dst[nn+j]=recon[2*i].recon[j];
  if(m.choices[1].accepted)dst[2*nn+j]=recon[2*i+1].recon[j];
  if(m.zero_needed)dst[3*nn+j]=reference[d.origin+(j/d.n)*d.stride+j%d.n];
 }
}
extern "C" __global__ void chain_rd_pack(const unsigned char* reference,const Region* regions,
 const AnchorResult* anchors,const gav1::ProjectedInverseOutput* recon,const ChainSummary* summary,
 unsigned char* output,unsigned count){chain_rd_pack_body(blockIdx.x,reference,regions,anchors,recon,summary,output,count);}
extern "C" __global__ void fused_chain_rd_pack(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;const auto route=blocks[b];const auto j=jobs[route.job];
 chain_rd_pack_body(route.local,reinterpret_cast<const unsigned char*>(j.reference),reinterpret_cast<const Region*>(j.regions),
 reinterpret_cast<const AnchorResult*>(j.anchors),reinterpret_cast<const gav1::ProjectedInverseOutput*>(j.recon),reinterpret_cast<const ChainSummary*>(j.summary),reinterpret_cast<unsigned char*>(j.output),j.count);
}


// Appended to the exact pinned R4 SM70 chain source. Same four launches,
// same candidate decision and header; only the two AC pixel slots are sent.
extern "C" __global__ void fused_chain_rd_pack_compact(
 const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;
 const auto route=blocks[b];const auto j=jobs[route.job];
 const unsigned i=route.local,t=threadIdx.x;
 const auto* regions=reinterpret_cast<const Region*>(j.regions);
 const auto* recon=reinterpret_cast<const gav1::ProjectedInverseOutput*>(j.recon);
 const auto* summary=reinterpret_cast<const ChainSummary*>(j.summary);
 const auto& m=summary[i];const unsigned nn=regions[i].n*regions[i].n;
 const unsigned* offsets=reinterpret_cast<const unsigned*>(regions+j.count);
 unsigned char* dst=reinterpret_cast<unsigned char*>(j.output)+offsets[i];
 if(t<29)reinterpret_cast<int*>(dst)[t]=reinterpret_cast<const int*>(&m)[t];
 dst+=116;
 for(unsigned k=t;k<nn;k+=128){
  if(m.choices[0].accepted)dst[k]=recon[2*i].recon[k];
  if(m.choices[1].accepted)dst[nn+k]=recon[2*i+1].recon[k];
 }
}

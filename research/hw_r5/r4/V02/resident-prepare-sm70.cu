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
// SM70 exact two-level reduction: all four 32-thread warps are active.
// Integer sums in this chain are bounded well within signed 64 bits.
// Four broadcast loads plus the final CTA barrier avoid any scratch
// overwrite while another warp is consuming this reduction's result.
__device__ __forceinline__ long long sum128(long long v,long long* s){
 const unsigned t=threadIdx.x,lane=t&31u,warp=t>>5;
 #pragma unroll
 for(int offset=16;offset;offset>>=1)v+=__shfl_down_sync(0xffffffffu,v,offset);
 if(!lane)s[warp]=v;
 __syncthreads();
 const long long z=s[0]+s[1]+s[2]+s[3];
 __syncthreads();
 return z;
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


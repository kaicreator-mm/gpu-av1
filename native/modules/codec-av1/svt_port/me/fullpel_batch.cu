// One CTA per native fullpel search. Four candidate groups; reuse 8x8 SADs
// for every square partition, keep earliest candidate on tie and existing best on equality.
#include "fullpel_contract.hpp"
using r9full::Search;using r9full::Best;
__device__ __forceinline__ unsigned ld4(const unsigned char*p){
 unsigned long long a=reinterpret_cast<unsigned long long>(p);
 const unsigned*b=reinterpret_cast<const unsigned*>(a&~3ull);unsigned s=(a&3)*8,u=b[0];return s?__funnelshift_r(u,b[1],s):u;
}
__device__ __forceinline__ void improve(unsigned long long& best,unsigned sad,unsigned k){
 unsigned long long v=(static_cast<unsigned long long>(sad)<<32)|k;if(v<best)best=v;
}
extern "C" __global__ void r9_fullpel(const unsigned char*src,const unsigned char*ref,const Search*jobs,const Best*initial,Best*out,unsigned n){
 unsigned j=blockIdx.x;if(j>=n)return;Search q=jobs[j];
 unsigned tid=threadIdx.x,g=tid>>6,l=tid&63,bx=0,by=0;
 #pragma unroll
 for(unsigned i=0;i<3;i++){bx|=((l>>(2*i))&1)<<i;by|=((l>>(2*i+1))&1)<<i;}
 __shared__ unsigned leaves[4][64];
 __shared__ unsigned long long best[4][85];
 for(unsigned i=tid;i<340;i+=256)best[i/85][i%85]=~0ull;
 __syncthreads();
 for(unsigned start=0;start<q.sw*q.sh;start+=4){
  unsigned k=start+g,active=k<q.sw*q.sh,sad=0;
  if(active){
   unsigned x=k%q.sw,y=k/q.sw;
   for(unsigned a=0;a<8;a+=q.sub?2:1){
    const unsigned char*s=src+q.so+(by*8+a)*q.ss+bx*8;const unsigned char*r=ref+q.ro+(y+by*8+a)*q.rs+x+bx*8;
    sad+=__vsadu4(ld4(s),ld4(r))+__vsadu4(ld4(s+4),ld4(r+4));
   }sad*=q.sub?2:1;
  }
  leaves[g][l]=sad;__syncthreads();
  if(active){
   improve(best[g][l],sad,k);
   if(l<16){unsigned v=0;for(unsigned i=0;i<4;i++)v+=leaves[g][l*4+i];improve(best[g][64+l],v,k);}
   if(l<4){unsigned v=0;for(unsigned i=0;i<16;i++)v+=leaves[g][l*16+i];improve(best[g][80+l],v,k);}
   if(!l){unsigned v=0;for(unsigned i=0;i<64;i++)v+=leaves[g][i];improve(best[g][84],v,k);}
  }
  __syncthreads();
 }
 if(tid<85){
  unsigned long long k=~0ull;for(unsigned i=0;i<4;i++)if(best[i][tid]<k)k=best[i][tid];
  Best v=initial[j*85+tid];
  if(k!=~0ull&&unsigned(k>>32)<v.sad){unsigned c=unsigned(k);v.sad=unsigned(k>>32);v.mv=(unsigned(static_cast<unsigned short>(q.oy+int(c/q.sw)))<<16)|static_cast<unsigned short>(q.ox+int(c%q.sw));}
  out[j*85+tid]=v;
 }
}

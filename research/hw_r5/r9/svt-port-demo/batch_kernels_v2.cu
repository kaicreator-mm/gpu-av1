// Research prototype: one CTA/search, eight warps independently evaluate candidates.
// Packed source/reference arenas use offsets, no SVT host pointers on device.
struct Search { unsigned so,ro,ss,rs,raw,bw,bh,sw,sh,skip; };
struct Result { unsigned sad,x,y; };
// v2: packed four-pixel SAD, width-specialized indexing, same row-major tie.
__device__ __forceinline__ unsigned ld4(const unsigned char* p){
 unsigned long long a=reinterpret_cast<unsigned long long>(p);
 const unsigned* b=reinterpret_cast<const unsigned*>(a&~3ull);
 unsigned s=(a&3)*8,u=b[0];
 return s?__funnelshift_r(u,b[1],s):u;
}
template<unsigned W> __device__ unsigned sad4(const unsigned char* src,const unsigned char* ref,Search q,unsigned x,unsigned y,unsigned lane){
 unsigned sum=0;
 for(unsigned i=lane;i<(W/4)*q.bh;i+=32){
  unsigned a=(i%(W/4))*4,b=i/(W/4);
  unsigned u=ld4(src+q.so+b*q.ss+a);
  unsigned v=ld4(ref+q.ro+y*q.raw+x+b*q.rs+a);
  sum+=__vsadu4(u,v);
 }
 return sum;
}
extern "C" __global__ void me_batch(const unsigned char* src,const unsigned char* ref,const Search* jobs,Result* out,unsigned n){
 unsigned j=blockIdx.x;if(j>=n)return;
 Search q=jobs[j];unsigned lane=threadIdx.x&31,warp=threadIdx.x>>5;
 unsigned long long best=~0ull;
 for(unsigned k=warp;k<q.sw*q.sh;k+=8){
  unsigned x=k%q.sw,y=k/q.sw;
  if(q.bw==16 && q.bh<=16 && q.skip && !(y&1))continue;
  unsigned sum=0;
  switch(q.bw){
   case 4:sum=sad4<4>(src,ref,q,x,y,lane);break;
   case 8:sum=sad4<8>(src,ref,q,x,y,lane);break;
   case 16:sum=sad4<16>(src,ref,q,x,y,lane);break;
   case 32:sum=sad4<32>(src,ref,q,x,y,lane);break;
   case 64:sum=sad4<64>(src,ref,q,x,y,lane);break;
   default:for(unsigned i=lane;i<q.bw*q.bh;i+=32){unsigned a=i%q.bw,b=i/q.bw;int d=int(src[q.so+b*q.ss+a])-int(ref[q.ro+y*q.raw+x+b*q.rs+a]);sum+=d<0?-d:d;}
  }
  for(int off=16;off;off>>=1)sum+=__shfl_down_sync(0xffffffffu,sum,off);
  if(!lane){unsigned long long key=(static_cast<unsigned long long>(sum)<<32)|k;if(key<best)best=key;}
 }
 __shared__ unsigned long long winners[8];if(!lane)winners[warp]=best;__syncthreads();
 if(!threadIdx.x){for(unsigned i=0;i<8;i++)if(winners[i]<best)best=winners[i];
  if(best==~0ull)out[j]={0xffffffu,0xffffffffu,0xffffffffu};
  else {unsigned k=static_cast<unsigned>(best);out[j]={static_cast<unsigned>(best>>32),k%q.sw,k/q.sw};}
 }
}
// Exact fast EOB pruning primitive from full_loop.c, one warp per independent TXB.
// Assumes host supplies valid scan permutation, EOB, dequant and shift.
struct Txb { unsigned off,scan_off,eob,shift,dq0,dq1; };
extern "C" __global__ void eob_batch(const int* coeff,int* qc,int* dqc,const short* scan,
 const Txb* jobs,unsigned* eob,unsigned n){
 unsigned j=blockIdx.x*8+(threadIdx.x>>5),lane=threadIdx.x&31;
 if(j>=n)return;Txb t=jobs[j];
 unsigned last=0;
 for(unsigned i=lane;i<t.eob;i+=32){
  unsigned rc=scan[t.scan_off+i];long long c=coeff[t.off+rc];if(c<0)c=-c;
  unsigned dq=rc?t.dq1:t.dq0,z=dq+((dq*70+64)>>7);
  if(qc[t.off+rc]!=0 && (c<<(1+t.shift))>=z && i+1>last)last=i+1;
 }
 for(int off=16;off;off>>=1){unsigned v=__shfl_down_sync(0xffffffffu,last,off);if(v>last)last=v;}
 last=__shfl_sync(0xffffffffu,last,0);
 for(unsigned i=last+lane;i<t.eob;i+=32){unsigned rc=scan[t.scan_off+i];qc[t.off+rc]=0;dqc[t.off+rc]=0;}
 if(!lane)eob[j]=last;
}

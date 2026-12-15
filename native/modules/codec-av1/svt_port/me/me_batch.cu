// R9 B01 HME SAD batch implementation, SM70; exact native scalar tie/skip semantics.
// Small-window variant: eight independent searches per CTA, one candidate/lane.
// Heavy variant: one search per CTA, eight warps process candidates cooperatively.
// Host validates descriptor/arena bounds, groups by measured route, retains versioned backing.
#include "me_contract.hpp"
using r9me::Search;using r9me::Result;
__device__ __forceinline__ unsigned ld4(const unsigned char* p){
    unsigned long long a=reinterpret_cast<unsigned long long>(p);
    const unsigned* b=reinterpret_cast<const unsigned*>(a&~3ull);
    unsigned s=(a&3)*8,u=b[0];return s?__funnelshift_r(u,b[1],s):u;
}
__device__ __forceinline__ unsigned long long key(unsigned sad,unsigned k){
    return (static_cast<unsigned long long>(sad)<<32)|k;
}
__device__ __forceinline__ bool omitted(Search q,unsigned y){return q.bw==16&&q.bh<=16&&q.skip&&!(y&1);}
__device__ __forceinline__ Result result(Search q,unsigned long long best){
    if(best==~0ull)return {r9me::no_sad,q.initial_x,q.initial_y};
    unsigned k=static_cast<unsigned>(best);
    return {static_cast<unsigned>(best>>32),static_cast<int>(k%q.sw),static_cast<int>(k/q.sw)};
}
template<unsigned W> __device__ __forceinline__ unsigned sad_lanes(const unsigned char* s,const unsigned char* r,Search q,unsigned x,unsigned y){
    unsigned sad=0;
    for(unsigned b=0;b<q.bh;++b) {
        const unsigned char* a=s+q.so+b*q.ss;const unsigned char* c=r+q.ro+y*q.raw+x+b*q.rs;
        #pragma unroll
        for(unsigned i=0;i<W;i+=4)sad+=__vsadu4(ld4(a+i),ld4(c+i));
    }
    return sad;
}
template<unsigned W> __device__ __forceinline__ unsigned sad_warp(const unsigned char* s,const unsigned char* r,Search q,unsigned x,unsigned y,unsigned lane){
    unsigned sum=0;
    for(unsigned i=lane;i<(W/4)*q.bh;i+=32){
        unsigned a=(i%(W/4))*4,b=i/(W/4);
        sum+=__vsadu4(ld4(s+q.so+b*q.ss+a),ld4(r+q.ro+y*q.raw+x+b*q.rs+a));
    }
    return sum;
}
__device__ unsigned scalar(const unsigned char* s,const unsigned char* r,Search q,unsigned x,unsigned y,unsigned lane,unsigned step){
    unsigned sum=0;
    for(unsigned i=lane;i<q.bw*q.bh;i+=step){
        unsigned a=i%q.bw,b=i/q.bw;int d=int(s[q.so+b*q.ss+a])-int(r[q.ro+y*q.raw+x+b*q.rs+a]);
        sum+=d<0?-d:d;
    }
    return sum;
}
extern "C" __global__ void r9_me_small(const unsigned char* src,const unsigned char* ref,const Search* jobs,Result* out,unsigned n){
    unsigned lane=threadIdx.x&31,j=blockIdx.x*8+(threadIdx.x>>5);if(j>=n)return;
    Search q=jobs[j];unsigned long long best=~0ull;
    for(unsigned k=lane;k<q.sw*q.sh;k+=32){
        unsigned x=k%q.sw,y=k/q.sw;if(omitted(q,y))continue;
        unsigned s;
        switch(q.bw){
            case 4:s=sad_lanes<4>(src,ref,q,x,y);break;
            case 8:s=sad_lanes<8>(src,ref,q,x,y);break;
            case 16:s=sad_lanes<16>(src,ref,q,x,y);break;
            case 32:s=sad_lanes<32>(src,ref,q,x,y);break;
            case 64:s=sad_lanes<64>(src,ref,q,x,y);break;
            default:s=scalar(src,ref,q,x,y,0,1);
        }
        unsigned long long v=key(s,k);if(v<best)best=v;
    }
    for(int off=16;off;off>>=1){auto v=__shfl_down_sync(0xffffffffu,best,off);if(v<best)best=v;}
    if(!lane)out[j]=result(q,best);
}
extern "C" __global__ void r9_me_large(const unsigned char* src,const unsigned char* ref,const Search* jobs,Result* out,unsigned n){
    unsigned j=blockIdx.x;if(j>=n)return;
    Search q=jobs[j];unsigned lane=threadIdx.x&31,warp=threadIdx.x>>5;unsigned long long best=~0ull;
    for(unsigned k=warp;k<q.sw*q.sh;k+=8){
        unsigned x=k%q.sw,y=k/q.sw;if(omitted(q,y))continue;
        unsigned s;
        switch(q.bw){
            case 4:s=sad_warp<4>(src,ref,q,x,y,lane);break;
            case 8:s=sad_warp<8>(src,ref,q,x,y,lane);break;
            case 16:s=sad_warp<16>(src,ref,q,x,y,lane);break;
            case 32:s=sad_warp<32>(src,ref,q,x,y,lane);break;
            case 64:s=sad_warp<64>(src,ref,q,x,y,lane);break;
            default:s=scalar(src,ref,q,x,y,lane,32);
        }
        for(int off=16;off;off>>=1)s+=__shfl_down_sync(0xffffffffu,s,off);
        if(!lane){auto v=key(s,k);if(v<best)best=v;}
    }
    __shared__ unsigned long long winners[8];
    if(!lane)winners[warp]=best;__syncthreads();
    if(!threadIdx.x){for(unsigned i=0;i<8;++i)if(winners[i]<best)best=winners[i];out[j]=result(q,best);}
}

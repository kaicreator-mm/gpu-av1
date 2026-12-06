// A03: same all-plane integer SSE and lexicographic motion search.
// Shared host/device arithmetic; no candidate removal or new search strategy.
#ifdef __CUDACC__
#define MW __device__ __forceinline__
#else
#define MW inline
#endif
namespace motion_warp {
MW int ab(int x){return x<0?-x:x;}
MW bool legal(int x,int y,int dx,int dy,int w,int h){
    return x+dx>=0&&y+dy>=0&&x+dx+64<=w&&y+dy+64<=h;
}
template<int L> MW int partial(const unsigned char* src,const unsigned char* ref,
    int w,int h,int x,int y,int dx,int dy,int lane){
    int e=0;
    for(int p=0;p<3;++p){
        int s=p?2:1,n=64/s,stride=w/s,off=p?w*h+(p-1)*w*h/4:0;
        const auto a=src+off+(y/s)*stride+x/s;
        const auto b=ref+off+((y+dy)/s)*stride+(x+dx)/s;
        for(int i=lane;i<n*n;i+=L){
            int j=(i/n)*stride+i%n,d=int(a[j])-int(b[j]);e+=d*d;
        }
    }
    return e;
}
// e <= 399513600; tie fields hold Manhattan distance 0..64,
// dy and dx -32..32. Exact lexicographic order, 50-bit key.
constexpr unsigned long long invalid=~0ULL;
MW unsigned long long key(int e,int dx,int dy){
    return (static_cast<unsigned long long>(e)<<21)|
        (static_cast<unsigned long long>(ab(dx)+ab(dy))<<14)|
        (static_cast<unsigned long long>(dy+32)<<7)|static_cast<unsigned>(dx+32);
}
MW void write(long long* o,long long zero,unsigned long long best,int count){
    o[0]=zero;o[1]=best!=invalid;o[2]=best==invalid?0:int(best&127)-32;
    o[3]=best==invalid?0:int((best>>7)&127)-32;
    o[4]=best==invalid?-1:static_cast<long long>(best>>21);o[5]=count;
}
#ifdef __CUDACC__
MW unsigned shfl(unsigned v,int k){
    unsigned o;asm volatile("shfl.sync.bfly.b32 %0, %1, %2, 31, -1;" : "=r"(o):"r"(v),"r"(k));return o;
}
MW int sum(int v){for(int k=16;k;k>>=1)v+=int(shfl(unsigned(v),k));return v;}
MW unsigned long long minimum(unsigned long long v){
    for(int k=16;k;k>>=1){
        unsigned lo=shfl(unsigned(v),k),hi=shfl(unsigned(v>>32),k);
        auto other=(static_cast<unsigned long long>(hi)<<32)|lo;
        if(other<v)v=other;
    }
    return v;
}
MW void score_block(const unsigned char* src,const unsigned char* ref,long long* scores,int w,int h,int radius,int step){
    int k=blockIdx.x%289,sb=blockIdx.x/289,dx=step*(k%17)-radius,dy=step*(k/17)-radius;
    int x=64*(sb%(w/64)),y=64*(sb/(w/64)),t=threadIdx.x;
    if(!legal(x,y,dx,dy,w,h)){if(t==0)scores[blockIdx.x]=-1;return;}
    __shared__ int sums[4];
    int e=sum(partial<128>(src,ref,w,h,x,y,dx,dy,t));
    if(!(t&31))sums[t>>5]=e;
    __syncthreads();
    if(t==0)scores[blockIdx.x]=sums[0]+sums[1]+sums[2]+sums[3];
}
MW void reduce_block(const long long* scores,long long* out,int radius,int step){
    int t=threadIdx.x,sb=blockIdx.x,count=0;
    auto best=invalid;auto row=scores+sb*289;
    for(int k=t;k<289;k+=32){
        auto e=row[k];if(e<0)continue;
        ++count;if(k==144)continue;
        auto v=key(int(e),step*(k%17)-radius,step*(k/17)-radius);
        if(v<best)best=v;
    }
    count=sum(count);best=minimum(best);
    if(t==0)write(out+sb*6,row[144],best,count);
}
#endif
}
#ifdef __CUDACC__
extern "C" __global__ void score_warp(const unsigned char* src,const unsigned char* ref,long long* scores,int w,int h,int radius){
    motion_warp::score_block(src,ref,scores,w,h,radius,2);
}
extern "C" __global__ void coarse32_warp(const unsigned char* src,const unsigned char* ref,long long* scores,int w,int h,int radius){
    motion_warp::score_block(src,ref,scores,w,h,radius,4);
}
extern "C" __global__ void reduce_warp(const long long* scores,long long* out,int radius){
    motion_warp::reduce_block(scores,out,radius,2);
}
extern "C" __global__ void coarse_reduce32_warp(const long long* scores,long long* out,int radius){
    motion_warp::reduce_block(scores,out,radius,4);
}
extern "C" __global__ void fine32_warp(const unsigned char* src,const unsigned char* ref,long long* out,int w,int h){
    using namespace motion_warp;
    int sb=blockIdx.x,x=64*(sb%(w/64)),y=64*(sb/(w/64)),t=threadIdx.x,lane=t&31,warp=t>>5;
    long long* o=out+sb*6;int cx=int(o[2]),cy=int(o[3]);
    __shared__ unsigned long long keys[4];
    auto best=invalid;
    // Each warp evaluates up to two of the eight fine positions.
    for(int k=warp;k<8;k+=4){
        int pos=k+(k>=4),dx=cx+2*(pos%3)-2,dy=cy+2*(pos/3)-2;
        if((dx||dy)&&ab(dx)<=32&&ab(dy)<=32&&legal(x,y,dx,dy,w,h)){
            int e=sum(partial<32>(src,ref,w,h,x,y,dx,dy,lane));
            auto v=key(e,dx,dy);if(v<best)best=v;
        }
    }
    if(lane==0)keys[warp]=best;
    __syncthreads();
    if(t==0){
        best=key(int(o[4]),cx,cy);
        for(int k=0;k<4;++k)if(keys[k]<best)best=keys[k];
        write(o,o[0],best,int(o[5]));
    }
}
#endif
#undef MW

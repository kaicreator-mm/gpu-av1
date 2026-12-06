// AV1 8-bit CDEF: scalar reference-independent implementation.
#pragma once
#ifndef __CUDACC__
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#define FILTER_FN inline
#define FILTER_CONST static constexpr
#else
#define FILTER_FN __device__ __forceinline__
#define FILTER_CONST __device__ __constant__
#endif
namespace cdef_native {
FILTER_FN int minimum(int a,int b){return a<b?a:b;}
FILTER_FN int maximum(int a,int b){return a>b?a:b;}
FILTER_FN int clamp(int a,int lo,int hi){return minimum(maximum(a,lo),hi);}
FILTER_FN int absolute(int a){return a<0?-a:a;}
FILTER_CONST int dirs[8][2][2]={
    {{1,-1},{2,-2}},{{1,0},{2,-1}},{{1,0},{2,0}},{{1,0},{2,1}},
    {{1,1},{2,2}},{{0,1},{1,2}},{{0,1},{0,2}},{{0,1},{-1,2}}};
FILTER_FN int msb(int x){int n=0;while(x>1){x>>=1;++n;}return n;}
FILTER_FN int direction(const unsigned char* a,int stride,int& var){
    int sum[8][15]={},count[8][15]={};
    for(int y=0;y<8;++y)for(int x=0;x<8;++x){
        const int v=int(a[y*stride+x])-128;
        const int k[8]={y+x,y+x/2,y,3+y-x/2,7+y-x,3-y/2+x,x,y/2+x};
        for(int d=0;d<8;++d){sum[d][k[d]]+=v;++count[d][k[d]];}
    }
    long long cost[8]={};int best=0;
    for(int d=0;d<8;++d){
        for(int k=0;k<15;++k)if(count[d][k])cost[d]+=static_cast<long long>(sum[d][k])*sum[d][k]*(840/count[d][k]);
        if(cost[d]>cost[best])best=d;
    }
    var=int((cost[best]-cost[(best+4)%8])>>10);return best;
}
FILTER_FN int adjust(int p,int var){return var?(p*(4+minimum(12,msb(var>>6)))+8)>>4:0;}
FILTER_FN int constrain(int diff,int strength,int damping){
    if(!strength)return 0;
    const int mag=absolute(diff);
    const int v=minimum(mag,maximum(0,strength-(mag>>maximum(0,damping-msb(strength)))));
    return diff<0?-v:v;
}
FILTER_FN unsigned char pixel(const unsigned char* src,int w,int h,int x,int y,int dir,int pri,int sec,int damping){
    const int c=src[y*w+x];int sum=0,lo=c,hi=c;
    for(int k=0;k<3;++k){
        const int strength=k?sec:pri;if(!strength)continue;
        const int d=(dir+(k==1?2:k==2?6:0))%8;
        for(int t=0;t<2;++t){
            const int weight=k?2-t:(pri&1)?3:4-2*t;
            for(int s=-1;s<=1;s+=2){
                const int xx=x+s*dirs[d][t][0],yy=y+s*dirs[d][t][1];
                if(xx<0||yy<0||xx>=w||yy>=h)continue;
                const int v=src[yy*w+xx];lo=minimum(lo,v);hi=maximum(hi,v);
                sum+=weight*constrain(v-c,strength,damping);
            }
        }
    }
    const int shifted=8+sum-(sum<0);
    const int rounded=shifted>=0?shifted/16:-((-shifted+15)/16);
    const int val=c+rounded;
    return static_cast<unsigned char>(pri&&sec?clamp(val,lo,hi):val);
}
}

#undef FILTER_FN
#undef FILTER_CONST

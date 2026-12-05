// AV1 8-bit CDEF: scalar reference-independent implementation.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdlib>
namespace cdef_native {
static constexpr int dirs[8][2][2]={
    {{1,-1},{2,-2}},{{1,0},{2,-1}},{{1,0},{2,0}},{{1,0},{2,1}},
    {{1,1},{2,2}},{{0,1},{1,2}},{{0,1},{0,2}},{{0,1},{-1,2}}};
static inline int msb(int x){int n=0;while(x>1){x>>=1;++n;}return n;}
static inline int direction(const unsigned char* a,int stride,int& var){
    int sum[8][15]={},count[8][15]={};
    for(int y=0;y<8;++y)for(int x=0;x<8;++x){
        const int v=int(a[y*stride+x])-128;
        const int k[8]={y+x,y+x/2,y,3+y-x/2,7+y-x,3-y/2+x,x,y/2+x};
        for(int d=0;d<8;++d){sum[d][k[d]]+=v;++count[d][k[d]];}
    }
    int64_t cost[8]={};int best=0;
    for(int d=0;d<8;++d){
        for(int k=0;k<15;++k)if(count[d][k])cost[d]+=int64_t(sum[d][k])*sum[d][k]*(840/count[d][k]);
        if(cost[d]>cost[best])best=d;
    }
    var=int((cost[best]-cost[(best+4)%8])>>10);return best;
}
static inline int adjust(int p,int var){return var?(p*(4+std::min(12,msb(var>>6)))+8)>>4:0;}
static inline int constrain(int diff,int strength,int damping){
    if(!strength)return 0;
    const int mag=std::abs(diff);
    const int v=std::min(mag,std::max(0,strength-(mag>>std::max(0,damping-msb(strength)))));
    return diff<0?-v:v;
}
static inline unsigned char pixel(const unsigned char* src,int w,int h,int x,int y,int dir,int pri,int sec,int damping){
    const int c=src[y*w+x];int sum=0,lo=c,hi=c;
    for(int k=0;k<3;++k){
        const int strength=k?sec:pri;if(!strength)continue;
        const int d=(dir+(k==1?2:k==2?6:0))%8;
        for(int t=0;t<2;++t){
            const int weight=k?2-t:(pri&1)?3:4-2*t;
            for(int s:{-1,1}){
                const int xx=x+s*dirs[d][t][0],yy=y+s*dirs[d][t][1];
                if(xx<0||yy<0||xx>=w||yy>=h)continue;
                const int v=src[yy*w+xx];lo=std::min(lo,v);hi=std::max(hi,v);
                sum+=weight*constrain(v-c,strength,damping);
            }
        }
    }
    const int shifted=8+sum-(sum<0);
    const int rounded=shifted>=0?shifted/16:-((-shifted+15)/16);
    const int val=c+rounded;
    return static_cast<unsigned char>(pri&&sec?std::clamp(val,lo,hi):val);
}
}

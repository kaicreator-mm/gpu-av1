// Bounded 8-bit 4:2:0 loop filter. AV1 7.14, same profile as g06i/deblock.py.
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
namespace deblock_native {
FILTER_FN int minimum(int a,int b){return a<b?a:b;}
FILTER_FN int maximum(int a,int b){return a>b?a:b;}
FILTER_FN int clamp(int a,int lo,int hi){return minimum(maximum(a,lo),hi);}
FILTER_FN int absolute(int a){return a<0?-a:a;}
FILTER_FN int clamp_s(int v) {return clamp(v,-128,127);}
// Floor division, including negative values; do not rely on signed right shift.
FILTER_FN int shift(int v,int n) {return v>=0?v>>n:-((-v+(1<<n)-1)>>n);}
struct Thresholds {int limit,blimit,hev;};
FILTER_FN Thresholds thresholds(int level,int sharp) {
    int limit=maximum(1,level>>(sharp>4?2:sharp?1:0));
    if(sharp)limit=minimum(9-sharp,limit);
    return {limit,2*(level+2)+limit,level>>4};
}
FILTER_FN void sample(unsigned char* q,int step,bool chroma,Thresholds t) {
    int p[4],r[4];const int n=chroma?3:4;
    for(int j=0;j<n;++j){p[j]=q[-(j+1)*step];r[j]=q[j*step];}
    if(2*absolute(p[0]-r[0])+absolute(p[1]-r[1])/2>t.blimit)return;
    bool flat=true;
    for(int j=1;j<n;++j){
        if(absolute(p[j]-p[j-1])>t.limit||absolute(r[j]-r[j-1])>t.limit)return;
        flat=flat&&absolute(p[j]-p[0])<=1&&absolute(r[j]-r[0])<=1;
    }
    if(flat){
        int k=chroma?2:3,k2=chroma?1:0,s=3;
        if(!chroma){
            bool wide=true;
            for(int j=5;j<=7;++j)wide=wide&&absolute(q[-j*step]-p[0])<=1&&absolute(q[(j-1)*step]-r[0])<=1;
            if(wide){k=6;k2=1;s=4;}
        }
        int vals[12];
        for(int i=-k;i<k;++i){
            int sum=1<<(s-1);
            for(int j=-k;j<=k;++j)sum+=q[clamp(i+j,-k-1,k)*step]*(absolute(j)<=k2?2:1);
            vals[i+k]=sum>>s;
        }
        for(int i=-k;i<k;++i)q[i*step]=static_cast<unsigned char>(vals[i+k]);
    }else{
        bool hev=absolute(p[1]-p[0])>t.hev||absolute(r[1]-r[0])>t.hev;
        int f=clamp_s((hev?clamp_s(p[1]-r[1]):0)+3*(r[0]-p[0]));
        int f1=shift(clamp_s(f+4),3),f2=shift(clamp_s(f+3),3);
        q[0]=static_cast<unsigned char>(clamp_s(r[0]-128-f1)+128);
        q[-step]=static_cast<unsigned char>(clamp_s(p[0]-128+f2)+128);
        if(!hev){
            f=shift(f1+1,1);
            q[step]=static_cast<unsigned char>(clamp_s(r[1]-128-f)+128);
            q[-2*step]=static_cast<unsigned char>(clamp_s(p[1]-128+f)+128);
        }
    }
}
}

#undef FILTER_FN
#undef FILTER_CONST

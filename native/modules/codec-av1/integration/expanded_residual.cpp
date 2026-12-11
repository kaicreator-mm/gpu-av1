// Bounded research projector, distinct ABI; no legacy coefficient changes.
#include <algorithm>
#include <cstdint>
#include <cstdlib>
using I=std::int64_t;
static I round_ratio(I n,I d){return n>=0?(n+d/2)/d:-((-n+d/2)/d);}
#ifndef D01_FREQUENCY64
#define D01_PROJECT d01_project_prefix
#define D01_COUNTS (count!=15&&count!=31)
#else
#define D01_PROJECT d01_project_prefix64
#define D01_COUNTS (count!=63)
#endif
extern "C" int D01_PROJECT(int n,const unsigned char* src,const unsigned char* rec,
 const int* basis,const I* norms,int count,int cap,int* out){
    if((n!=16&&n!=32&&n!=64)||!src||!rec||!basis||!norms||!out||
       D01_COUNTS||(cap!=63&&cap!=255))return 1;
    I residual[4096];
    const int pixels=n*n;
    for(int i=0;i<pixels;++i)residual[i]=I(src[i])-rec[i];
    for(int k=0;k<count;++k){
        const int* b=basis+k*pixels;I dot=0,norm=0;
        for(int i=0;i<pixels;++i){if(b[i]<-128||b[i]>127)return 2;dot+=residual[i]*b[i];norm+=I(b[i])*b[i];}
        if(norm<=0||norm!=norms[k])return 3;
        const I q=std::clamp(round_ratio(32*dot,norm),I(-cap),I(cap));out[k]=int(q);
        if(q)for(int i=0;i<pixels;++i)residual[i]-=round_ratio(q*I(b[i]),32);
    }
    return 0;
}

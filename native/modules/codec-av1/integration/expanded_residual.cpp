// Bounded research projector, distinct ABI; no legacy coefficient changes.
#include <algorithm>
#include <cstdint>
#include <cstdlib>
using I=std::int64_t;
static I round_ratio(I n,I d){return n>=0?(n+d/2)/d:-((-n+d/2)/d);}
extern "C" int d01_project_prefix(int n,const unsigned char* src,const unsigned char* rec,
 const int* basis,const I* norms,int count,int cap,int* out){
    if((n!=16&&n!=32&&n!=64)||!src||!rec||!basis||!norms||!out||
       (count!=15&&count!=31)||(cap!=63&&cap!=255))return 1;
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

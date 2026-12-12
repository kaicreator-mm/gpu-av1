// Fixed expanded residual anchor: preserve the exact DC choice/tie order,
// fuse reconstruction and 31 sequential AC projections in byte domain.
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <tuple>
#include <immintrin.h>
using I=std::int64_t;
static I ratio(I n,I d){return n>=0?(n+d/2)/d:-((-n+d/2)/d);}
static bool size_ok(int n){return n==16||n==32||n==64;}
// Residual |r| <= 255+31*1020=31875. At most 512 samples/lane,
// |basis| <=128; each signed 32-bit lane is bounded by 2088960000.
// Total dot and rounding use signed 64-bit. No basis-order change.
static_assert(512LL*31875*128<INT32_MAX);
__attribute__((target("avx2")))
static int project(int n,const unsigned char* src,const unsigned char* rec,const int* basis,const I* norms,int* out){
    const int count=n*n;alignas(32) int residual[4096];
    for(int i=0;i<count;++i)residual[i]=int(src[i])-rec[i];
    const auto zero=_mm256_setzero_si256(),lo=_mm256_set1_epi32(-128),hi=_mm256_set1_epi32(127);
    for(int k=0;k<31;++k){
        const int* b=basis+k*count;auto dot=zero,norm=zero;
        for(int i=0;i<count;i+=8){
            auto v=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+i));
            if(_mm256_movemask_epi8(_mm256_or_si256(_mm256_cmpgt_epi32(lo,v),_mm256_cmpgt_epi32(v,hi))))return 1;
            auto r=_mm256_load_si256(reinterpret_cast<const __m256i*>(residual+i));
            dot=_mm256_add_epi32(dot,_mm256_mullo_epi32(r,v));
            norm=_mm256_add_epi32(norm,_mm256_mullo_epi32(v,v));
        }
        alignas(32) int ds[8],ns[8];
        _mm256_store_si256(reinterpret_cast<__m256i*>(ds),dot);_mm256_store_si256(reinterpret_cast<__m256i*>(ns),norm);
        I d=0,m=0;for(int i=0;i<8;++i){d+=ds[i];m+=ns[i];}
        if(m<=0||m!=norms[k])return 2;
        I q=std::clamp(ratio(32*d,m),I(-255),I(255));out[k]=int(q);
        if(q){
            auto factor=_mm256_set1_epi32(int(q)),half=_mm256_set1_epi32(16);
            for(int i=0;i<count;i+=8){
                auto v=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+i));
                auto prod=_mm256_mullo_epi32(v,factor);
                auto mag=_mm256_srli_epi32(_mm256_add_epi32(_mm256_abs_epi32(prod),half),5);
                auto delta=_mm256_sign_epi32(mag,prod);
                auto r=_mm256_load_si256(reinterpret_cast<const __m256i*>(residual+i));
                _mm256_store_si256(reinterpret_cast<__m256i*>(residual+i),_mm256_sub_epi32(r,delta));
            }
        }
    }
    return 0;
}
extern "C" unsigned d01_anchor32_features(){__builtin_cpu_init();return __builtin_cpu_supports("avx2")?1u:0u;}
extern "C" int d01_intra_anchor32(int n,const unsigned char* src,int pred,const int* levels,const int* basis,const I* norms,int* q,I* error,unsigned char* rec,int* out){
    if(!size_ok(n)||!src||!levels||!basis||!norms||!q||!error||!rec||!out||pred<0||pred>255||!d01_anchor32_features())return 1;
    I s=0,ss=0;for(int i=0;i<n*n;++i){I x=src[i];s+=x;ss+=x*x;}
    std::tuple<I,int,int> best{INT64_MAX,0,0};
    for(int k=-1023;k<=1023;++k){int r=levels[k+1023];if(r<-16384||r>16383)return 2;
        I c=std::clamp(pred+r,0,255);best=std::min(best,std::tuple<I,int,int>{ss-2*c*s+n*n*c*c,std::abs(k),k});}
    *q=std::get<2>(best);*error=std::get<0>(best);
    std::fill(rec,rec+n*n,static_cast<unsigned char>(std::clamp(pred+levels[*q+1023],0,255)));
    return project(n,src,rec,basis,norms,out);
}
static int inter_anchor(int n,const unsigned char* src,const unsigned char* pred,const int* pairs,int count,const int* basis,const I* norms,int* chosen,I* error,unsigned char* rec,int* out,bool dc_gate){
    if(!size_ok(n)||!src||!pred||!pairs||!basis||!norms||!chosen||!error||!rec||!out||count<1||count>6||!d01_anchor32_features())return 1;
    std::tuple<I,int,int,int> best{INT64_MAX,0,0,0};int pick=-1;
    for(int k=0;k<count;++k){int r=pairs[2*k],q=pairs[2*k+1];if(r<-16384||r>16383||q<-1023||q>1023)return 2;
        I e=0;for(int i=0;i<n*n;++i){int d=int(src[i])-std::clamp(int(pred[i])+r,0,255);e+=I(d)*d;}
        auto v=std::tuple<I,int,int,int>{e,std::abs(q),q,r};if(v<best){best=v;pick=k;}}
    if(pick<0)return 3;
    *chosen=pick;*error=std::get<0>(best);int r=pairs[2*pick];
    for(int i=0;i<n*n;++i)rec[i]=static_cast<unsigned char>(std::clamp(int(pred[i])+r,0,255));
    if(dc_gate&&*error<=I(n)*n*36){std::fill(out,out+31,0);return 0;}
    return project(n,src,rec,basis,norms,out);
}
extern "C" int d01_inter_anchor32(int n,const unsigned char* src,const unsigned char* pred,const int* pairs,int count,const int* basis,const I* norms,int* chosen,I* error,unsigned char* rec,int* out){
    return inter_anchor(n,src,pred,pairs,count,basis,norms,chosen,error,rec,out,false);
}
// Separate explicit research entry, never selected by the legacy anchor.
extern "C" int d01_inter_anchor32_dc36(int n,const unsigned char* src,const unsigned char* pred,const int* pairs,int count,const int* basis,const I* norms,int* chosen,I* error,unsigned char* rec,int* out){
    return inter_anchor(n,src,pred,pairs,count,basis,norms,chosen,error,rec,out,true);
}

// G02 fixed-profile exact integer analysis. No floating RD or entropy changes.
#include <cstdint>
#include <algorithm>
#include <tuple>
#include <cstdlib>
using I = std::int64_t;
static I ratio(I n,I d) { return n>=0?(n+d/2)/d:-((-n+d/2)/d); }
static bool size_ok(int n) { return n==16 || n==32 || n==64; }
extern "C" int choose_dc(int n,const int* src,int pred,const int* levels,int* out) {
    if(!size_ok(n)||!src||!levels||!out||pred<0||pred>255)return 1;
    I s=0,ss=0;const int count=n*n;
    for(int i=0;i<count;++i){I v=src[i];if(v<0||v>255)return 1;s+=v;ss+=v*v;}
    std::tuple<I,int,int> best{INT64_MAX,0,0};
    for(int q=-1023;q<=1023;++q){
        I r=levels[q+1023];if(r < -16384 || r > 16383)return 1;
        I c=std::clamp(I(pred)+r,I(0),I(255));
        best=std::min(best,std::tuple<I,int,int>{ss-2*c*s+count*c*c,std::abs(q),q});
    }
    *out=std::get<2>(best);return 0;
}
extern "C" int project_ac(int n,const int* src,const int* rec,const int* basis,
                          const I* norms,int* out) {
    if(!size_ok(n)||!src||!rec||!basis||!norms||!out)return 1;
    const int count=n*n;I residual[4096];
    for(int i=0;i<count;++i){
        if(src[i]<0||src[i]>255||rec[i]<0||rec[i]>255)return 1;
        residual[i]=I(src[i])-rec[i];
    }
    for(int k=0;k<15;++k){
        const int* b=basis+k*count;
        I dot=0,norm=0;
        for(int i=0;i<count;++i){I v=b[i];if(v<-128||v>127)return 1;dot+=residual[i]*v;norm+=v*v;}
        if(norm<=0||norm!=norms[k])return 1;
        I q=std::clamp(ratio(32*dot,norm),I(-63),I(63));
        out[k]=int(q);
        if(q)for(int i=0;i<count;++i)residual[i]-=ratio(q*I(b[i]),32);
    }
    return 0;
}
extern "C" int block_sse(int n,const int* src,const int* rec,I* out) {
    if(!size_ok(n)||!src||!rec||!out)return 1;
    I s=0;
    for(int i=0;i<n*n;++i){
        if(src[i]<0||src[i]>255||rec[i]<0||rec[i]>255)return 1;
        I r=I(src[i])-rec[i];s+=r*r;
    }
    *out=s;return 0;
}

// Score the exact existing F02 candidate set. Candidate construction and tie
// semantics stay unchanged; only the pixel loop is native.
extern "C" int choose_inter(int n,const int* src,const int* pred,const int* pairs,int count,int* chosen,I* sse){
    if(!size_ok(n)||!src||!pred||!pairs||!chosen||!sse||count<1||count>6)return 1;
    for(int i=0;i<n*n;++i)if(src[i]<0||src[i]>255||pred[i]<0||pred[i]>255)return 1;
    std::tuple<I,int,int,int> best{INT64_MAX,0,0,0};
    for(int j=0;j<count;++j){
        const int r=pairs[2*j],q=pairs[2*j+1];
        if(r<-16384||r>16383||q<-1023||q>1023)return 1;
        I error=0;
        for(int i=0;i<n*n;++i){
            I v=I(src[i])-std::clamp(I(pred[i])+r,I(0),I(255));error+=v*v;
        }
        auto candidate=std::tuple<I,int,int,int>{error,std::abs(q),q,r};
        if(candidate<best){best=candidate;*chosen=j;}
    }
    *sse=std::get<0>(best);return 0;
}

// Fused exact inter DC score, reconstruction and sequential AC proposal.
using ProjectFn=int(*)(int,const int*,const int*,const int*,const I*,int*);
static int inter_anchor_impl(ProjectFn project,int n,const unsigned char* src,const unsigned char* pred,
    const int* pairs,int count,const int* basis,const I* norms,int* selected,I* error,
    unsigned char* rec,int* ac){
    if(!size_ok(n)||!src||!pred||!pairs||!basis||!norms||!selected||!error||!rec||!ac
       ||count<1||count>6)return 1;
    int a[4096],b[4096],recon[4096],choice=-1;
    for(int i=0;i<n*n;++i){a[i]=src[i];b[i]=pred[i];}
    if(choose_inter(n,a,b,pairs,count,&choice,error)||choice<0||choice>=count)return 2;
    int r=pairs[choice*2];I check=0;
    for(int i=0;i<n*n;++i){
        recon[i]=std::clamp(b[i]+r,0,255);rec[i]=static_cast<unsigned char>(recon[i]);
        I d=I(a[i])-recon[i];check+=d*d;
    }
    if(check!=*error||project(n,a,recon,basis,norms,ac))return 3;
    *selected=choice;return 0;
}

// Adaptive byte-domain anchor; reuse the established exact integer search
// and projection. No full inverse descriptor or unused intermediate arrays.
static int intra_anchor_impl(ProjectFn project,int n,const unsigned char* src,int pred,
    const int* levels,const int* basis,const I* norms,int* selected,I* error,
    unsigned char* rec,int* ac){
    if(!size_ok(n)||!src||!levels||!basis||!norms||!selected||!error||!rec||!ac
       ||pred<0||pred>255)return 1;
    int a[4096],recon[4096],q=0;
    for(int i=0;i<n*n;++i)a[i]=src[i];
    if(choose_dc(n,a,pred,levels,&q)||q<-1023||q>1023)return 2;
    const int pixel=std::clamp(pred+levels[q+1023],0,255);
    I s=0;
    for(int i=0;i<n*n;++i){
        recon[i]=pixel;rec[i]=static_cast<unsigned char>(pixel);
        I d=I(a[i])-pixel;s+=d*d;
    }
    if(project(n,a,recon,basis,norms,ac))return 3;
    *selected=q;*error=s;return 0;
}

extern "C" int inter_anchor(int n,const unsigned char* src,const unsigned char* pred,
    const int* pairs,int count,const int* basis,const I* norms,int* selected,I* error,
    unsigned char* rec,int* ac){
    return inter_anchor_impl(project_ac,n,src,pred,pairs,count,basis,norms,selected,error,rec,ac);
}
extern "C" int intra_anchor(int n,const unsigned char* src,int pred,
    const int* levels,const int* basis,const I* norms,int* selected,I* error,
    unsigned char* rec,int* ac){
    return intra_anchor_impl(project_ac,n,src,pred,levels,basis,norms,selected,error,rec,ac);
}

// Narrow internal codec interface: at most two sparse AC alternatives,
// one shared prediction and source. Reuse the normative E01 inverse,
// preserve ticket/error location, return only consumed pixels and SSE.
extern "C" int inverse_native(const int*,int*,unsigned,int);
extern "C" int sparse_recon_q(int n,int qi,const unsigned char* src,const unsigned char* pred,
    const int* coeff,int count,int* status,I* errors,unsigned char* recon) {
    if((n!=32&&n!=64)||qi<128||qi>240||qi%16||!src||!pred||!coeff||!status||!errors||!recon||count<1||count>2)return 1;
    constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
    constexpr int in_stride=5123,out_stride=9218;
    int in[2*in_stride]={},out[2*out_stride]={};
    for(int b=0;b<count;++b){
        int* a=in+b*in_stride;
        a[0]=n;a[1]=qi;a[2]=b;
        bool mixed=false;
        for(int k=0;k<16;++k){
            int q=coeff[b*16+k],lim=k?63:1023;
            if(q < -lim || q > lim)return 2;
            a[3+scan[k]]=q;if(k&&q)mixed=true;
        }
        if(!mixed)return 2;
        for(int i=0;i<n*n;++i)a[1027+i]=pred[i];
    }
    if(inverse_native(in,out,count,1))return 3;
    for(int b=0;b<count;++b){
        const int* o=out+b*out_stride;
        if(o[0]!=b||o[1]<0)return 4;
        status[b]=o[1];errors[b]=-1;
        if(o[1])continue;
        I s=0;
        for(int i=0;i<1024;++i)if(o[2+i]<-32768||o[2+i]>32767)return 5;
        for(int i=0;i<n*n;++i){
            int v=o[5122+i];
            if(v<0||v>255||o[1026+i]<-16384||o[1026+i]>16383)return 5;
            recon[b*n*n+i]=static_cast<unsigned char>(v);
            I d=I(src[i])-v;s+=d*d;
        }
        errors[b]=s;
    }
    return 0;
}

// Zero residual is the existing motion prediction, not an inverse transform.
// Compact byte-domain SSE avoids marshalling two 4096-element int arrays.
extern "C" int byte_sse(int n,const unsigned char* a,const unsigned char* b,I* result){
    if(!size_ok(n)||!a||!b||!result)return 1;
    I s=0;
    for(int i=0;i<n*n;++i){int d=int(a[i])-int(b[i]);s+=d*d;}
    *result=s;return 0;
}

// AVX2 variant of the exact byte-domain SSE operation. The maximum
// total is 4096*255^2 < INT32_MAX; signed 16-bit differences and
// madd_epi16 pairwise squares are exact. No global -mavx2 requirement.
#if (defined(__x86_64__) || defined(__i386__)) && (defined(__GNUC__) || defined(__clang__))
#include <immintrin.h>
#define AV1_HAVE_AVX2_VARIANT 1
static bool has_avx2(){
    __builtin_cpu_init();
    return __builtin_cpu_supports("avx2");
}
__attribute__((target("avx2")))
static I byte_sse_avx2_impl(const unsigned char* a,const unsigned char* b,int count){
    __m256i acc=_mm256_setzero_si256();
    for(int i=0;i<count;i+=16){
        __m256i x=_mm256_cvtepu8_epi16(_mm_loadu_si128(reinterpret_cast<const __m128i*>(a+i)));
        __m256i y=_mm256_cvtepu8_epi16(_mm_loadu_si128(reinterpret_cast<const __m128i*>(b+i)));
        __m256i d=_mm256_sub_epi16(x,y);
        acc=_mm256_add_epi32(acc,_mm256_madd_epi16(d,d));
    }
    alignas(32) int sums[8];_mm256_store_si256(reinterpret_cast<__m256i*>(sums),acc);
    I result=0;for(int v:sums)result+=v;return result;
}
// Sequential basis projection: vectorize pixels, never reorder basis updates.
// |residual| <= 255 + 15*252 = 4035. |basis| <=128.
// Even the complete dot is <= 4096*4035*128 < INT32_MAX;
// lane accumulation is safe. Reduce to int64 before multiplying by 32.
// Signed round-to-nearest ties away from zero is preserved exactly.
__attribute__((target("avx2")))
static int project_avx2_impl(int n,const int* src,const int* rec,const int* basis,const I* norms,int* out){
    const int count=n*n;alignas(32) int residual[4096];
    const __m256i zero=_mm256_setzero_si256(),maxpix=_mm256_set1_epi32(255);
    const __m256i lo=_mm256_set1_epi32(-128),hi=_mm256_set1_epi32(127);
    for(int i=0;i<count;i+=8){
        auto a=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(src+i));
        auto b=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(rec+i));
        auto bad=_mm256_or_si256(_mm256_or_si256(_mm256_cmpgt_epi32(zero,a),_mm256_cmpgt_epi32(a,maxpix)),
                  _mm256_or_si256(_mm256_cmpgt_epi32(zero,b),_mm256_cmpgt_epi32(b,maxpix)));
        if(_mm256_movemask_epi8(bad))return 1;
        _mm256_store_si256(reinterpret_cast<__m256i*>(residual+i),_mm256_sub_epi32(a,b));
    }
    for(int k=0;k<15;++k){
        const int* b=basis+k*count;auto dot=zero,norm=zero;
        for(int i=0;i<count;i+=8){
            auto v=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+i));
            if(_mm256_movemask_epi8(_mm256_or_si256(_mm256_cmpgt_epi32(lo,v),_mm256_cmpgt_epi32(v,hi))))return 1;
            auto r=_mm256_load_si256(reinterpret_cast<const __m256i*>(residual+i));
            dot=_mm256_add_epi32(dot,_mm256_mullo_epi32(r,v));
            norm=_mm256_add_epi32(norm,_mm256_mullo_epi32(v,v));
        }
        alignas(32) int ds[8],ns[8];
        _mm256_store_si256(reinterpret_cast<__m256i*>(ds),dot);
        _mm256_store_si256(reinterpret_cast<__m256i*>(ns),norm);
        I d=0,m=0;for(int i=0;i<8;++i){d+=ds[i];m+=ns[i];}
        if(m<=0||m!=norms[k])return 1;
        I q=std::clamp(ratio(32*d,m),I(-63),I(63));out[k]=int(q);
        if(q){
            const auto factor=_mm256_set1_epi32(int(q)),half=_mm256_set1_epi32(16);
            for(int i=0;i<count;i+=8){
                auto v=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+i));
                auto prod=_mm256_mullo_epi32(v,factor);
                auto magnitude=_mm256_srli_epi32(_mm256_add_epi32(_mm256_abs_epi32(prod),half),5);
                auto delta=_mm256_sign_epi32(magnitude,prod);
                auto r=_mm256_load_si256(reinterpret_cast<const __m256i*>(residual+i));
                _mm256_store_si256(reinterpret_cast<__m256i*>(residual+i),_mm256_sub_epi32(r,delta));
            }
        }
    }
    return 0;
}
#else
#define AV1_HAVE_AVX2_VARIANT 0
static bool has_avx2(){return false;}
#endif
extern "C" unsigned hw_cpu_features(){return has_avx2()?1u:0u;}
extern "C" int byte_sse_avx2(int n,const unsigned char* a,const unsigned char* b,I* result){
    if(!size_ok(n)||!a||!b||!result)return 1;
    if(!has_avx2())return 2;
#if AV1_HAVE_AVX2_VARIANT
    *result=byte_sse_avx2_impl(a,b,n*n);return 0;
#else
    return 2;
#endif
}

extern "C" int project_ac_avx2(int n,const int* src,const int* rec,const int* basis,const I* norms,int* out){
    if(!size_ok(n)||!src||!rec||!basis||!norms||!out)return 1;
    if(!has_avx2())return 2;
#if AV1_HAVE_AVX2_VARIANT
    return project_avx2_impl(n,src,rec,basis,norms,out);
#else
    return 2;
#endif
}
extern "C" int intra_anchor_avx2(int n,const unsigned char* src,int pred,
    const int* levels,const int* basis,const I* norms,int* selected,I* error,
    unsigned char* rec,int* ac){
    if(!has_avx2())return 2;
    return intra_anchor_impl(project_ac_avx2,n,src,pred,levels,basis,norms,selected,error,rec,ac);
}
extern "C" int inter_anchor_avx2(int n,const unsigned char* src,const unsigned char* pred,
    const int* pairs,int count,const int* basis,const I* norms,int* selected,I* error,
    unsigned char* rec,int* ac){
    if(!has_avx2())return 2;
    return inter_anchor_impl(project_ac_avx2,n,src,pred,pairs,count,basis,norms,selected,error,rec,ac);
}
extern "C" int sparse_recon(int n,const unsigned char* src,const unsigned char* pred,
    const int* coeff,int count,int* status,I* errors,unsigned char* recon){
    return sparse_recon_q(n,128,src,pred,coeff,count,status,errors,recon);
}

#include "subpel.h"
extern "C" int predict_subpel(const unsigned char* ref,int width,int height,int stride,
    int x,int y,int n,int dx16,int dy16,unsigned char* out){
    if(!ref||!out||(n!=16&&n!=32&&n!=64)||width<n||height<n-8||stride<width||
       x<0||y<0||x+n>width||y>=height||dx16<-512||dx16>512||dy16<-512||dy16>512)return 1;
    subpel::predict(ref,width,height,stride,x,y,n,dx16,dy16,out);
    return 0;
}

// Bounded full search for a 32/64 luma square and its 420 chroma.
// Keep the same even-integer vector domain and tie order as fixed SB64.
extern "C" int partition_search(const unsigned char* src,const unsigned char* ref,
    int w,int h,int x,int y,int n,int radius,int* out,I* error){
    if(!src||!ref||!out||!error||(n!=32&&n!=64)||(radius!=16&&radius!=32)||
       w<=0||h<=0||w>1920||h>1088||w%64||h%64||x<0||y<0||x%32||y%32||x+n>w||y+n>h)return 1;
    std::tuple<I,int,int,int> best{INT64_MAX,0,0,0};
    for(int dy=-radius;dy<=radius;dy+=2)for(int dx=-radius;dx<=radius;dx+=2){
        if((!dx&&!dy)||x+dx<0||y+dy<0||x+dx+n>w||y+dy+n>h)continue;
        I s=0;
        for(int p=0;p<3;++p){
            const int scale=p?2:1,pw=w/scale,pn=n/scale,off=p?w*h+(p-1)*w*h/4:0;
            const auto* a=src+off+(y/scale)*pw+x/scale;
            const auto* b=ref+off+((y+dy)/scale)*pw+(x+dx)/scale;
            for(int j=0;j<pn;++j)for(int i=0;i<pn;++i){
                int d=int(a[j*pw+i])-int(b[j*pw+i]);s+=d*d;
            }
        }
        best=std::min(best,std::tuple<I,int,int,int>{s,std::abs(dx)+std::abs(dy),dy,dx});
    }
    if(std::get<0>(best)==INT64_MAX)return 1;
    *error=std::get<0>(best);out[0]=8*std::get<2>(best);out[1]=8*std::get<3>(best);return 0;
}
#include "deblock.h"
// In-place visible frame only. The caller owns the buffer; reject all invalid
// arguments before the first mutation. SB maps are row-major.
// 0: full prediction/TX, 1: four prediction leaves, 2: luma TX-only split.
static int deblock420_impl(unsigned char* frame,int length,int w,int h,
    const unsigned char* splits,int count,int level,int chroma,int sharp,bool tx_only,const unsigned char* grid=nullptr,int grid_count=0){
    if(!frame||!splits||!((w==192&&h==256)||(w==640&&h==384)||
        (w==1920&&(h==1080||h==1088)))||length!=w*h*3/2||
        count!=(w/64)*((h+63)/64)||level<0||level>63||chroma<0||chroma>63||
        sharp<0||sharp>7||(!level&&chroma))return 1;
    for(int i=0;i<count;++i)if(splits[i]>(tx_only?2:1)||(h%64&&splits[i]))return 1;
    if(grid){
        if(h%64||grid_count!=(w/16)*(h/16)||tx_only)return 1;
        const int cols=w/16,rows=h/16;
        for(int y=0;y<rows;++y)for(int x=0;x<cols;++x){
            const int size=grid[y*cols+x];
            if(size!=16&&size!=32&&size!=64)return 1;
            if(size==64&&splits[(y/4)*(w/64)+x/4])return 1;
            const int k=size/16,ox=x/k*k,oy=y/k*k;
            for(int j=oy;j<oy+k;++j)for(int i=ox;i<ox+k;++i)
                if(grid[j*cols+i]!=size)return 1;
        }
    }else if(grid_count)return 1;
    if(!level)return 0;
    for(int p=0;p<3;++p){
        const int s=p?2:1,n=(!p&&grid)?16:32/s,pw=w/s,ph=h/s,lvl=p?chroma:level;
        const auto t=deblock_native::thresholds(lvl,sharp);
        if(lvl){
            auto internal_edge=[&](int x,int y){
                const auto kind=splits[(y/(2*n))*(w/64)+x/(2*n)];
                return kind==1||(!p&&kind==2);
            };
            // All prediction boundaries filter; luma-only TX boundaries do
            // not create chroma edges. The TX-only mode implies !skip.
            // All admitted TX sizes are >=16; filter length is unchanged.
            for(int y=0;y<ph;y+=n)for(int x=n;x<pw;x+=n){
                if(!p&&grid){if(x%grid[(y/16)*(w/16)+x/16])continue;}
                else if((x/n)%2&&!internal_edge(x,y))continue;
                for(int j=0;j<std::min(n,ph-y);++j)
                    deblock_native::sample(frame+(y+j)*pw+x,1,p!=0,t);
            }
            for(int y=n;y<ph;y+=n)for(int x=0;x<pw;x+=n){
                if(!p&&grid){if(y%grid[(y/16)*(w/16)+x/16])continue;}
                else if((y/n)%2&&!internal_edge(x,y))continue;
                for(int j=0;j<n;++j)
                    deblock_native::sample(frame+y*pw+x+j,pw,p!=0,t);
            }
        }
        frame+=pw*ph;
    }
    return 0;
}

extern "C" int deblock420(unsigned char* frame,int length,int w,int h,
    const unsigned char* splits,int count,int level,int chroma,int sharp){
    return deblock420_impl(frame,length,w,h,splits,count,level,chroma,sharp,false);
}
extern "C" int deblock420_tx(unsigned char* frame,int length,int w,int h,
    const unsigned char* splits,int count,int level,int chroma,int sharp){
    return deblock420_impl(frame,length,w,h,splits,count,level,chroma,sharp,true);
}

extern "C" int deblock420_grid(unsigned char* frame,int length,int w,int h,
    const unsigned char* splits,int count,int level,int chroma,int sharp,
    const unsigned char* grid,int grid_count){
    if(!grid)return 1;
    return deblock420_impl(frame,length,w,h,splits,count,level,chroma,sharp,false,grid,grid_count);
}

#include "cdef.h"
#include <cstring>
extern "C" int cdef420(const unsigned char* src,unsigned char* dst,int length,int w,int h,
    const unsigned char* skip,int count,int damping,int yp,int ys,int cp,int cs){
    auto sec_ok=[](int x){return x==0||x==1||x==2||x==4;};
    if(!src||!dst||src==dst||!skip||!((w==192&&h==256)||(w==640&&h==384)||(w==1920&&h==1088))||
        length!=w*h*3/2||count!=(w/32)*(h/32)||damping<3||damping>6||
        yp<0||yp>15||cp<0||cp>15||!sec_ok(ys)||!sec_ok(cs))return 1;
    for(int i=0;i<count;++i)if(skip[i]>1)return 1;
    std::memcpy(dst,src,length);
    if(!(yp||ys||cp||cs))return 0;
    for(int y=0;y<h;y+=8)for(int x=0;x<w;x+=8){
        if(skip[(y/32)*(w/32)+x/32])continue;
        int var=0;const int dir=cdef_native::direction(src+y*w+x,w,var);
        for(int p=0;p<3;++p){
            const int s=p?2:1,pw=w/s,ph=h/s,n=8/s,off=p?w*h+(p-1)*w*h/4:0;
            const int strength=p?cp:yp,pri=p?cp:cdef_native::adjust(yp,var),sec=p?cs:ys;
            if(!pri&&!sec)continue;
            for(int j=y/s;j<y/s+n;++j)for(int i=x/s;i<x/s+n;++i)
                dst[off+j*pw+i]=cdef_native::pixel(src+off,pw,ph,i,j,strength?dir:0,pri,sec,damping-(p!=0));
        }
    }
    return 0;
}

// Restricted Wiener restoration. All luma RUs use H=[0,0,t,128-2t,t,0,0],
// V=identity. Read immutable post-CDEF input; preserve both chroma planes.
extern "C" int wiener420_h(const unsigned char* src,unsigned char* dst,int length,int w,int h,int tap){
    if(!src||!dst||src==dst||!((w==192&&h==256)||(w==640&&h==384)||(w==1920&&h==1088))||
        length!=w*h*3/2||tap<1||tap>46)return 1;
    std::memcpy(dst,src,length);
    for(int y=0;y<h;++y)for(int x=0;x<w;++x){
        const int i=y*w+x;
        const int v=tap*(src[y*w+std::max(0,x-1)]+src[y*w+std::min(w-1,x+1)])+(128-2*tap)*src[i];
        const int mid=std::clamp((v+16384+4)/8,0,8191);
        dst[i]=static_cast<unsigned char>(std::clamp((mid-2048+8)/16,0,255));
    }
    return 0;
}

// Seven-tap separable luma Wiener. The first stripe is 56 rows; the
// subsequent stripes are 64 rows. Internal context comes from deblock,
// while frame extensions come from CDEF. Chroma is copied unchanged.
#include <vector>
static bool wiener_kernel(const int* taps,int k[2][7],bool chroma){
    constexpr int lo[]={-5,-23,-17},hi[]={10,8,46};
    for(int p=0;p<2;++p){
        int sum=0;
        for(int i=0;i<3;++i){
            const int t=taps[p*3+i];if(t<lo[i]||t>hi[i]||(chroma&&i==0&&t))return false;
            k[p][i]=k[p][6-i]=t;sum+=t;
        }
        k[p][3]=128-2*sum;
    }
    return true;
}
static void wiener_plane(const unsigned char* src,const unsigned char* pre,
    unsigned char* dst,int w,int h,const int k[2][7],int scale){
    std::vector<int> buf(size_t(w)*(64/scale+6));
    for(int start=0;start<h;){
        const int end=std::min(h,start?start+64/scale:56/scale);
        for(int y=start-3;y<end+3;++y){
            const unsigned char* a=src;
            int row=std::clamp(y,0,h-1);
            if(y<start&&start){a=pre;row=std::max(start-2,y);}
            if(y>=end&&end<h){a=pre;row=std::min(end+1,y);}
            for(int x=0;x<w;++x){
                int sum=16388;
                for(int j=0;j<7;++j)sum+=k[1][j]*a[row*w+std::clamp(x+j-3,0,w-1)];
                buf[(y-start+3)*w+x]=std::clamp(sum/8,0,8191);
            }
        }
        for(int y=start;y<end;++y)for(int x=0;x<w;++x){
            int sum=1024-262144;
            for(int j=0;j<7;++j)sum+=k[0][j]*buf[(y-start+j)*w+x];
            dst[y*w+x]=static_cast<unsigned char>(std::clamp(sum/2048,0,255));
        }
        start=end;
    }
}
static int wiener420_impl(const unsigned char* src,const unsigned char* pre,
    unsigned char* dst,int length,int w,int h,const int* taps,int planes){
    if(!src||!pre||!dst||src==dst||pre==dst||!taps||
        !((w==192&&h==256)||(w==640&&h==384)||(w==1920&&h==1088))||
        length!=w*h*3/2)return 1;
    int k[3][2][7];
    for(int p=0;p<planes;++p)if(!wiener_kernel(taps+6*p,k[p],p!=0))return 1;
    std::memcpy(dst,src,length);
    int off=0;
    for(int p=0;p<planes;++p){
        const int s=p?2:1,pw=w/s,ph=h/s;
        wiener_plane(src+off,pre+off,dst+off,pw,ph,k[p],s);
        off+=pw*ph;
    }
    return 0;
}
extern "C" int wiener420_2d(const unsigned char* src,const unsigned char* pre,
    unsigned char* dst,int length,int w,int h,const int* taps){
    return wiener420_impl(src,pre,dst,length,w,h,taps,1);
}
extern "C" int wiener420_yuv(const unsigned char* src,const unsigned char* pre,
    unsigned char* dst,int length,int w,int h,const int* taps){
    return wiener420_impl(src,pre,dst,length,w,h,taps,3);
}

// Full 8-bit luma SGRPROJ, with odd-row radius-two statistics.
extern "C" int sgr420(const unsigned char* src,const unsigned char* pre,
    unsigned char* dst,int length,int w,int h,int ep,int x0,int x1){
    if(!src||!pre||!dst||src==dst||pre==dst||
        !((w==192&&h==256)||(w==640&&h==384)||(w==1920&&h==1088))||
        length!=w*h*3/2||ep<0||ep>15||x0<-96||x0>31||x1<-32||x1>95||
        (ep>=10&&ep<=13&&x0)||(ep>=14&&x1!=95))return 1;
    constexpr int s2[]={140,112,93,80,70,58,47,37,30,25,0,0,0,0,56,22};
    constexpr int s1[]={3236,2158,1618,1438,1295,1177,1079,996,925,863,2589,1618,1177,925,0,0};
    const int pitch=w+2,q0=s2[ep]?x0:0,q1=s1[ep]?128-q0-x1:0;
    std::vector<int> a[2],b[2];
    for(int p=0;p<2;++p){a[p].resize(size_t(pitch)*66);b[p].resize(size_t(pitch)*66);}
    std::memcpy(dst,src,length);
    for(int start=0;start<h;){
        const int end=std::min(h,start?start+64:56);
        auto pixel=[&](int y,int x){
            const unsigned char* plane=src;int row=std::clamp(y,0,h-1);
            if(y<start&&start){plane=pre;row=std::max(start-2,y);}
            if(y>=end&&end<h){plane=pre;row=std::min(end+1,y);}
            return int(plane[row*w+std::clamp(x,0,w-1)]);
        };
        for(int p=0;p<2;++p){
            const int r=2-p,scale=p?s1[ep]:s2[ep],n=(2*r+1)*(2*r+1),recip=(4096+n/2)/n;
            if(!scale)continue;
            for(int y=start-1;y<=end;y+=r)for(int x=-1;x<=w;++x){
                int sum=0,sq=0;
                for(int dy=-r;dy<=r;++dy)for(int dx=-r;dx<=r;++dx){
                    int v=pixel(y+dy,x+dx);sum+=v;sq+=v*v;
                }
                const int z=int(std::min<int64_t>(255,(int64_t(n*sq-sum*sum)*scale+(1<<19))>>20));
                const int av=z==0?1:z==255?256:(256*z+(z+1)/2)/(z+1);
                const int i=(y-start+1)*pitch+x+1;
                a[p][i]=av;b[p][i]=((256-av)*sum*recip+2048)>>12;
            }
        }
        for(int y=start;y<end;++y)for(int x=0;x<w;++x){
            const int i=y*w+x,u=src[i],k=(y-start+1)*pitch+x+1;
            int total=u<<11;
            for(int p=0;p<2;++p){
                if(!(p?s1[ep]:s2[ep]))continue;
                int av=0,bv=0,shift=9;
                auto add=[&](int dy,int dx,int weight){
                    const int idx=k+dy*pitch+dx;
                    av+=weight*a[p][idx];bv+=weight*b[p][idx];
                };
                if(p){
                    for(int dy=-1;dy<=1;++dy)for(int dx=-1;dx<=1;++dx)add(dy,dx,dy&&dx?3:4);
                }else if((y-start)&1){
                    shift=8;for(int dx=-1;dx<=1;++dx)add(0,dx,dx?5:6);
                }else{
                    for(int dy:{-1,1})for(int dx=-1;dx<=1;++dx)add(dy,dx,dx?5:6);
                }
                const int f=(av*u+bv+(1<<(shift-1)))>>shift;
                total+=(p?q1:q0)*(f-(u<<4));
            }
            dst[i]=static_cast<unsigned char>(std::clamp((total+1024)/2048,0,255));
        }
        start=end;
    }
    return 0;
}
extern "C" int sgr420_r1(const unsigned char* src,const unsigned char* pre,
    unsigned char* dst,int length,int w,int h,int ep,int xqd){
    if(ep<10||ep>13)return 1;
    return sgr420(src,pre,dst,length,w,h,ep,0,xqd);
}

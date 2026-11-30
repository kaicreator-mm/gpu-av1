// Native direct gather and shared-source patch packing for matched C01 benchmark.
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <initializer_list>
#include <immintrin.h>
#include <omp.h>
#include <sched.h>
using B=std::uint8_t;using I=std::int32_t;using Q=std::uint64_t;using U=std::uint32_t;
static int clamp(int v,int n){return v<0?0:v>=n?n-1:v;}
static const B* row(const B* p,const I*d,int y){return p+d[0]+clamp(y,d[3])*d[1];}
static bool good(const I*d,std::size_t n){
 for(int k: {0,4}){if(d[k]<0||d[k+1]<d[k+2]||d[k+2]<1||d[k+3]<1||static_cast<Q>(d[k])+static_cast<Q>(d[k+1])*d[k+3]>n)return false;}
 return d[12]>=1&&d[12]<=64&&d[13]>=1&&d[13]<=64&&(d[14]==0||d[14]==1);
}
__attribute__((target("avx2"))) static Q span(const B*a,const B*b,int n,bool ssd){
 Q v=0;int i=0;
 if(ssd){
  for(;i+16<=n;i+=16){auto x=_mm256_cvtepu8_epi16(_mm_loadu_si128(reinterpret_cast<const __m128i*>(a+i)));auto y=_mm256_cvtepu8_epi16(_mm_loadu_si128(reinterpret_cast<const __m128i*>(b+i)));auto d=_mm256_sub_epi16(x,y);auto z=_mm256_madd_epi16(d,d);alignas(32) U t[8];_mm256_store_si256(reinterpret_cast<__m256i*>(t),z);for(U k:t)v+=k;}
 }else{
  for(;i+32<=n;i+=32){auto x=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(a+i));auto y=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+i));auto z=_mm256_sad_epu8(x,y);alignas(32) Q t[4];_mm256_store_si256(reinterpret_cast<__m256i*>(t),z);for(Q k:t)v+=k;}
 }
 for(;i<n;++i){int d=int(a[i])-int(b[i]);v+=ssd?d*d:d<0?-d:d;}
 return v;
}
static Q cost(const B*p,const I*d){
 Q sum=0;
 for(int y=0;y<d[13];++y){
  auto a=row(p,d,d[9]+y);auto b=row(p,d+4,d[11]+y);
  if(d[8]>=0&&d[8]+d[12]<=d[2]&&d[10]>=0&&d[10]+d[12]<=d[6])sum+=span(a+d[8],b+d[10],d[12],d[14]!=0);
  else for(int x=0;x<d[12];++x){int v=int(a[clamp(d[8]+x,d[2])])-int(b[clamp(d[10]+x,d[6])]);sum+=d[14]?v*v:v<0?-v:v;}
 }
 return sum;
}
extern "C" int direct_gather(const B*p,std::size_t size,const I*d,Q*out,U n,int threads){
 if(!p||!d||!out||n>16384||threads<1||threads>16||!__builtin_cpu_supports("avx2"))return 1;
 for(U i=0;i<n;++i)if(!good(d+16*i,size))return 1;
 int bad=0;omp_set_dynamic(0);
 #pragma omp parallel num_threads(threads) reduction(|:bad)
 {
  int k=omp_get_thread_num();int t=omp_get_num_threads();
  if(t!=threads||sched_getcpu()!=k)bad|=2;
  for(U i=n*U(k)/U(t);i<n*U(k+1)/U(t);++i)out[i]=cost(p,d+16*i);
 }
 return bad;
}
static void patch(const B*p,const I*d,int x,int y,int w,int h,B*out){
 for(int j=0;j<h;++j){auto a=row(p,d,y+j);
  if(x>=0&&x+w<=d[2])std::memcpy(out+j*w,a+x,w);
  else for(int i=0;i<w;++i)out[j*w+i]=a[clamp(x+i,d[2])];
 }
}
// Benchmark uniform request group only: exactly 128 candidates/share one source patch.
extern "C" int pack_gather(const B*p,std::size_t size,const I*d,U n,B*out,std::size_t cap,U*desc){
 if(!p||!d||!out||!desc||!n||n>16384||n%128)return 1;
 if(!good(d,size))return 1;
 int w=d[12],h=d[13],area=w*h;Q need=Q(n/128)*129*area;
 if(need!=cap)return 1;
 for(U i=0;i<n;++i){auto a=d+16*i;auto g=d+16*(i/128*128);
  if(!good(a,size)||a[12]!=w||a[13]!=h||std::memcmp(a,g,4*sizeof(I))||a[8]!=g[8]||a[9]!=g[9])return 1;
 }
 for(U i=0;i<n;++i){auto a=d+16*i;U base=(i/128)*129*U(area),b=base+(i%128+1)*U(area);
  if(i%128==0)patch(p,a,a[8],a[9],w,h,out+base);
  patch(p,a+4,a[10],a[11],w,h,out+b);
  desc[4*i]=base;desc[4*i+1]=b;desc[4*i+2]=area;desc[4*i+3]=a[14];
 }
 return 0;
}

// Matched-task B01 CPU comparator; independent from GPU candidate output path.
#include <cstdint>
#include <cstddef>
#include <immintrin.h>
using U8=std::uint8_t;using U32=std::uint32_t;using U64=std::uint64_t;
static bool valid(const U8* data,std::size_t size,const U32* desc,U64* out,U32 count){
 if(!data||!desc||!out||count>16384)return false;
 for(U32 i=0;i<count;++i){const auto* d=desc+4*i;
  if(d[2]<1||d[2]>4096||d[3]>1||d[0]>size||d[1]>size||d[2]>size-d[0]||d[2]>size-d[1])return false;
 }return true;
}
__attribute__((optimize("no-tree-vectorize"))) static U64 scalar_cost(const U8*a,const U8*b,U32 n,U32 metric){
 U64 sum=0;for(U32 j=0;j<n;++j){int d=int(a[j])-int(b[j]);sum+=U64(metric?d*d:(d<0?-d:d));}return sum;
}
__attribute__((target("avx2"))) static U64 avx2_cost(const U8*a,const U8*b,U32 n,U32 metric){
 U32 j=0;U64 sum=0;
 if(metric==0){
  __m256i acc=_mm256_setzero_si256();
  for(;n-j>=32;j+=32){const auto x=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(a+j));const auto y=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+j));acc=_mm256_add_epi64(acc,_mm256_sad_epu8(x,y));}
  alignas(32) U64 z[4];_mm256_store_si256(reinterpret_cast<__m256i*>(z),acc);for(auto v:z)sum+=v;
 }else{
  __m256i acc=_mm256_setzero_si256();
  for(;n-j>=16;j+=16){
   const auto x=_mm256_cvtepu8_epi16(_mm_loadu_si128(reinterpret_cast<const __m128i*>(a+j)));
   const auto y=_mm256_cvtepu8_epi16(_mm_loadu_si128(reinterpret_cast<const __m128i*>(b+j)));
   const auto d=_mm256_sub_epi16(x,y);acc=_mm256_add_epi32(acc,_mm256_madd_epi16(d,d));
  }
  alignas(32) U32 z[8];_mm256_store_si256(reinterpret_cast<__m256i*>(z),acc);for(auto v:z)sum+=v;
 }
 return sum+scalar_cost(a+j,b+j,n-j,metric);
}
extern "C" int metric_avx2_supported(){return __builtin_cpu_supports("avx2")?1:0;}
extern "C" int cpu_metric(const U8* data,std::size_t size,const U32* desc,U64* out,U32 count,int simd){
 if(!valid(data,size,desc,out,count)||(simd&&!metric_avx2_supported()))return 1;
 for(U32 i=0;i<count;++i){const auto* d=desc+4*i;out[i]=simd?avx2_cost(data+d[0],data+d[1],d[2],d[3]):scalar_cost(data+d[0],data+d[1],d[2],d[3]);}return 0;
}

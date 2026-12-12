// Research-only immutable per-quantizer anchor plan. Not selected by active encoder.
#include <immintrin.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <stdexcept>
#include <tuple>
#include <vector>
#include <memory>
using I=int64_t;
using Out=std::array<int,15>;
static I ratio(I x,I d){return x<0?-((-x+d/2)/d):(x+d/2)/d;}
struct Basis {
 int n;int q;std::vector<int16_t> packed;std::array<I,15> norm{};
 Basis(int n_,int q_,const int* b,const I* norms):n(n_),q(q_){
  if((n!=16&&n!=32&&n!=64)||q<128||q>240||q%16||!b||!norms)throw std::invalid_argument("plan");
  packed.reserve(15*n*n);for(int k=0;k<15;k++){
   for(int i=0;i<n*n;i++){int v=b[k*n*n+i];if(v<-128||v>127)throw std::invalid_argument("basis domain");norm[k]+=I(v)*v;packed.push_back(int16_t(v));}
   if(!norm[k]||norm[k]!=norms[k])throw std::invalid_argument("norm identity");
  }
 }
};
[[gnu::target("avx2"),gnu::noinline]] static Out packed(const Basis& bs,const uint8_t* src,const uint8_t* rec){int count=bs.n*bs.n;alignas(32) int16_t r[4096];Out out{};auto z=_mm256_setzero_si256();for(int i=0;i<count;i+=16){auto a=_mm256_cvtepu8_epi16(_mm_loadu_si128(reinterpret_cast<const __m128i*>(src+i)));auto b=_mm256_cvtepu8_epi16(_mm_loadu_si128(reinterpret_cast<const __m128i*>(rec+i)));_mm256_store_si256(reinterpret_cast<__m256i*>(r+i),_mm256_sub_epi16(a,b));}for(int k=0;k<15;k++){auto b=bs.packed.data()+k*count;auto dot=z;for(int i=0;i<count;i+=16){auto v=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+i));auto x=_mm256_load_si256(reinterpret_cast<const __m256i*>(r+i));dot=_mm256_add_epi32(dot,_mm256_madd_epi16(x,v));}alignas(32) int ds[8];_mm256_store_si256(reinterpret_cast<__m256i*>(ds),dot);I d=0;for(auto v:ds)d+=v;int q=int(std::clamp(ratio(32*d,bs.norm[k]),I(-63),I(63)));out[k]=q;if(q){auto f=_mm256_set1_epi16(short(q)),half=_mm256_set1_epi16(16);for(int i=0;i<count;i+=16){auto v=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(b+i));auto p=_mm256_mullo_epi16(v,f);auto mag=_mm256_srli_epi16(_mm256_add_epi16(_mm256_abs_epi16(p),half),5);auto delta=_mm256_sign_epi16(mag,p);auto x=_mm256_load_si256(reinterpret_cast<const __m256i*>(r+i));_mm256_store_si256(reinterpret_cast<__m256i*>(r+i),_mm256_sub_epi16(x,delta));}}}return out;}

[[gnu::target("avx2")]] static std::pair<int,I> dc(const uint8_t* src,const uint8_t* pred,int count,const int* pairs,int pc){
 auto best=std::tuple<I,int,int,int>{INT64_MAX,0,0,0};int choice=-1;
 for(int j=0;j<pc;j++){int r=pairs[2*j],q=pairs[2*j+1];if(r<-16384||r>16383||q<-1023||q>1023)throw std::runtime_error("DC domain");auto off=_mm256_set1_epi8(static_cast<char>(std::min(255,std::abs(r))));auto acc=_mm256_setzero_si256(),zero=acc;
 for(int i=0;i<count;i+=32){auto a=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(src+i));auto b=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(pred+i));b=r<0?_mm256_subs_epu8(b,off):_mm256_adds_epu8(b,off);auto lo=_mm256_sub_epi16(_mm256_unpacklo_epi8(a,zero),_mm256_unpacklo_epi8(b,zero));auto hi=_mm256_sub_epi16(_mm256_unpackhi_epi8(a,zero),_mm256_unpackhi_epi8(b,zero));acc=_mm256_add_epi32(acc,_mm256_madd_epi16(lo,lo));acc=_mm256_add_epi32(acc,_mm256_madd_epi16(hi,hi));}
 alignas(32) int32_t lanes[8];_mm256_store_si256(reinterpret_cast<__m256i*>(lanes),acc);I e=0;for(int v:lanes)e+=v;auto key=std::tuple<I,int,int,int>{e,std::abs(q),q,r};if(key<best){best=key;choice=int(j);}}
 return {choice,std::get<0>(best)};
}

// Caller owns lifetime and passes non-overlapping buffers. Immutable plan permits
// concurrent independent calls, no shared scratch. No per-call heap allocation.
extern "C" void* r6_anchor_plan_create(int n,int q,const int* b,const I* norms) noexcept {
 try{__builtin_cpu_init();if(!__builtin_cpu_supports("avx2"))return nullptr;return new Basis(n,q,b,norms);}catch(...){return nullptr;}
}
extern "C" void r6_anchor_plan_destroy(void* p) noexcept {delete static_cast<Basis*>(p);}
extern "C" int r6_anchor_inter(const void* p,int n,int q,const uint8_t* src,const uint8_t* pred,const int* pairs,int pc,int* chosen,I* error,uint8_t* rec,int* ac) noexcept {
 try{
  if(!p||!src||!pred||!pairs||!chosen||!error||!rec||!ac||pc<1||pc>6)return 1;
  const auto& b=*static_cast<const Basis*>(p);if((n!=16&&n!=32&&n!=64)||b.n!=n||b.q!=q)return 1;
  for(int j=0;j<pc;j++)if(pairs[2*j]<-16384||pairs[2*j]>16383||pairs[2*j+1]<-1023||pairs[2*j+1]>1023)return 2;
  auto [j,sse]=dc(src,pred,n*n,pairs,pc);if(j<0||j>=pc)return 3;
  uint8_t local[4096]{};int r=pairs[2*j];for(int i=0;i<n*n;i++)local[i]=uint8_t(std::clamp(int(pred[i])+r,0,255));
  auto out=packed(b,src,local);std::copy_n(local,n*n,rec);std::copy(out.begin(),out.end(),ac);*chosen=j;*error=sse;return 0;
 }catch(...){return 4;}
}

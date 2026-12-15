#include "residual_cta.hpp"
#include <array>
#include <cstdio>
#include <cstdint>
int main(){
 uint32_t seed=0x35281;
 auto rng=[&](){seed=seed*1664525u+1013904223u;return seed;};
 unsigned total=0,coeff=0,fail=0,cta_cases=0;
 for(int n:{4,8,16,32})for(int k=0;k<128;k++){
  std::array<uint8_t,40*32>s{},p{};std::array<int16_t,1024>r{};
  std::array<int32_t,1024>full{},out{},scratch{};
  for(int y=0;y<n;y++)for(int x=0;x<n;x++){s[y*40+x]=uint8_t(rng()>>24);p[y*40+x]=uint8_t(rng()>>24);if(k==0)s[y*40+x]=p[y*40+x];if(k==1){s[y*40+x]=255;p[y*40+x]=0;}if(k==2){s[y*40+x]=0;p[y*40+x]=255;}}
  r9tx::residual8(s.data(),40,p.data(),40,n,r.data());
  for(int y=0;y<n;y++)for(int x=0;x<n;x++)if(r[y*n+x]!=int(s[y*40+x])-int(p[y*40+x]))return 2;
  r9tx::transform(r.data(),n,n,0,full.data(),scratch.data());
  for(int shape=0;shape<4;shape++){
   std::array<int32_t,1024> parallel{};r9tx::cta_transform_host(r.data(),n,n,shape,parallel.data());
   r9tx::transform(r.data(),n,n,shape,out.data(),scratch.data());if(out!=parallel)return 4;++cta_cases;
  }
  for(int shape=1;shape<4;shape++){
   r9tx::transform(r.data(),n,n,shape,out.data(),scratch.data());
   int keep=shape==3?1:n>>shape;
   for(int y=0;y<n;y++)for(int x=0;x<n;x++){
    int32_t e=y<keep&&x<keep?full[y*n+x]:0;
    if(out[y*n+x]!=e){if(fail<8)printf("MISMATCH n=%d shape=%d k=%d x=%d y=%d got=%d exp=%d\n",n,shape,k,x,y,out[y*n+x],e);++fail;}
    ++coeff;
   }++total;
  }
 }
 printf("CTA_STAGE_HOST_EXACT cases=%u\n",cta_cases);printf("REDUCED_VS_FULL_SCALAR cases=%u coeffs=%u mismatches=%u\n",total,coeff,fail);return fail?3:0;
}

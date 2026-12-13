#include "compact_restore_simd.hpp"
#include <array>
#include <chrono>
#include <iostream>
#include <random>
#include <vector>
using gav1::compact_research::restore_sse;
int main(){
 std::mt19937 rng(208);
 uint64_t cases=0,pixels=0,checksum=0;
 for(unsigned n:{16u,32u,64u})for(unsigned stride:{n,n+1,960u,1920u}){
  std::vector<uint8_t> s(n*stride),r(n*stride),p(n*n),out(n*n),ref(n*n);
  for(auto& v:s)v=uint8_t(rng());
  for(auto& v:r)v=uint8_t(rng());
  for(auto& v:p)v=uint8_t(rng());
  for(int delta=-256;delta<=256;++delta)for(bool implicit:{false,true}){
   uint64_t expected=0;
   for(unsigned y=0;y<n;++y)for(unsigned x=0;x<n;++x){
    auto at=y*n+x;
    int v=implicit?std::clamp(int(r[y*stride+x])+delta,0,255):p[at];
    ref[at]=uint8_t(v);int d=int(s[y*stride+x])-v;expected+=d*d;
   }
   auto got=restore_sse(s.data(),implicit?r.data():p.data(),stride,n,delta,out.data(),implicit);
   if(got!=expected||out!=ref)return 1;
   ++cases;pixels+=n*n;checksum+=got;
  }
 }
 std::cout<<"PASS cases="<<cases<<" pixels="<<pixels<<" checksum="<<checksum<<"\n";
}

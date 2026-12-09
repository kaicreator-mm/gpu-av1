#include "resident_ingress.hpp"
#include <iostream>
#include <vector>
using namespace gav1;
void need(bool x){if(!x)throw std::runtime_error("contract");}
int main(){
 for(auto [w,h]:{std::pair{640u,384u},std::pair{1920u,1080u}}){
  std::vector<uint8_t> raw(size_t(w)*h*3/2),pad(resident_frame_extent(w,h));
  for(size_t i=0;i<raw.size();++i)raw[i]=uint8_t((i/37+i)%251);
  pack_resident_frame(w,h,raw,pad);size_t src=0,dst=0;
  for(unsigned p=0;p<3;++p){const auto scale=p?2u:1u,pw=w/scale,vh=h/scale,ph=((h+63)/64*64)/scale;
   for(unsigned y=0;y<ph;++y)for(unsigned x=0;x<pw;++x)need(pad[dst+size_t(y)*pw+x]==raw[src+size_t(std::min(y,vh-1))*pw+x]);
   src+=size_t(pw)*vh;dst+=size_t(pw)*ph;
  }
  need(src==raw.size()&&dst==pad.size());
  ResidentIngressState state;for(unsigned i=0;i<5;++i){state.begin();state.prove_intra(true,pad,pad);need(state.intra_ready());state.prove_inter(true,pad,pad);need(state.inter_ready());state.seal(true);}
  auto reject=[](auto f){try{f();return false;}catch(const std::logic_error&){return true;}};
  ResidentIngressState a;a.begin();need(reject([&]{a.prove_intra(false,pad,pad);})&&!a.intra_ready());
  ResidentIngressState b;b.begin();need(reject([&]{b.prove_inter(true,pad,pad);}));
  ResidentIngressState c;c.begin();c.prove_intra(true,pad,pad);auto wrong=pad;wrong[0]^=1;need(reject([&]{c.prove_inter(true,pad,wrong);})&&!c.inter_ready());
  ResidentIngressState d;d.begin();need(reject([&]{d.begin();}));
  ResidentIngressState e;e.begin();e.prove_intra(true,pad,pad);need(reject([&]{e.seal(true);}));
  need(reject([&]{pack_resident_frame(w,h,raw,std::span<uint8_t>(pad).first(pad.size()-1));}));
 }
 std::cout<<"2 geometries byte exact; 10 lifecycle cycles; 12 negative contracts PASS\n";
}

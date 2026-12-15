#include "me_native_abi.h"
#include "me_contract.hpp"
#include "fullpel_contract.hpp"
#include <array>
extern "C" uint32_t r9_me_abi_version(){return 1;}
extern "C" int r9_me_hme_v1(const R9HmeV1*j,R9HmeOutV1*out){
 if(!j||!out||!j->src||!j->ref)return -1;
 // Borrowed CPU owner buffers: only native accessible pixels, never packed
 // guard-byte loads. Bounded validation route, not measured performance.
 if(!j->sw||!j->sh||j->sw>512||j->sh>512||uint64_t(j->sw)*j->sh>256||
 !j->bw||j->bw>64||!j->bh||j->bh>64||j->skip>1||
 j->ss<j->bw||j->rs<j->bw||j->raw<j->bw||j->ss>32768||j->rs>32768||j->raw>32768)return 1;
 if(j->bw!=4&&j->bw!=8&&j->bw!=16&&j->bw!=32&&j->bw!=64)return 1;
 r9me::Search q{0,0,j->ss,j->rs,j->raw,j->bw,j->bh,j->sw,j->sh,j->skip,j->initial_x,j->initial_y};
 auto z=r9me::reference(j->src,j->ref,q);*out={z.sad,z.x,z.y};return 0;
}
extern "C" int r9_me_fullpel_v1(const R9FullpelV1*j,const R9BestV1*initial,R9BestV1*out){
 if(!j||!initial||!out||!j->src||!j->ref)return -1;
 if(!j->sw||!j->sh||j->sw>128||j->sh>128||uint64_t(j->sw)*j->sh>64||j->sub>1||
 j->ss<64||j->rs<j->sw+63||j->ss>32768||j->rs>32768)return 1;
 std::array<r9full::Best,85> b{};
 for(unsigned i=0;i<85;++i)b[i]={initial[i].sad,initial[i].mv};
 r9full::Search q{0,0,j->ss,j->rs,j->sw,j->sh,j->sub,j->ox,j->oy};
 r9full::reference(j->src,j->ref,q,b.data());
 for(unsigned i=0;i<85;++i)out[i]={b[i].sad,b[i].mv};
 return 0;
}

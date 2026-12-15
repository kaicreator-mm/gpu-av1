#include "me_native_arena.h"
#include "me_contract.hpp"
#include <atomic>
#include <cstdio>
namespace{
std::atomic<uint64_t> groups{},jobs{},accepted{},rejected{},geometry{},bounds{},l0{},l1{},l2{};
bool arena(const R9ArenaV1&a){
 return a.base&&a.descriptor&&a.bytes&&a.bytes<=UINT32_MAX&&a.stride&&a.width&&a.height&&a.stride>=a.width&&
 a.bytes>=uint64_t(a.stride)*a.height&&a.bit_depth==8&&!a.packed&&(a.scale==1||a.scale==2||a.scale==4);
}
bool offset(const R9ArenaV1&a,const uint8_t*p,uint32_t&out){
 auto b=reinterpret_cast<uintptr_t>(a.base),v=reinterpret_cast<uintptr_t>(p);
 if(v<b||v-b>=a.bytes||v-b>UINT32_MAX)return false;
 out=uint32_t(v-b);return true;
}
struct Report{~Report(){if(groups)std::fprintf(stderr,"R9_HME_ARENA groups=%llu jobs=%llu mapped=%llu rejected=%llu geometry=%llu bounds=%llu l0=%llu l1=%llu l2=%llu\n",
 (unsigned long long)groups.load(),(unsigned long long)jobs.load(),(unsigned long long)accepted.load(),(unsigned long long)rejected.load(),(unsigned long long)geometry.load(),(unsigned long long)bounds.load(),(unsigned long long)l0.load(),(unsigned long long)l1.load(),(unsigned long long)l2.load());}} report;
}
extern "C" int r9_me_hme_mapped_v1(const R9HmeArenaGroupV1*g,const R9HmeV1*j,uint32_t n,R9HmeOutV1*out,int32_t*status){
 if(!g||!j||!out||!status||!n||n>16)return -1;
 ++groups;jobs+=n;
 bool good=arena(g->src)&&arena(g->ref)&&g->src.picture==g->owner_picture&&g->src.scale==g->ref.scale&&g->src.width==g->ref.width&&g->src.height==g->ref.height&&g->list<2;
 for(uint32_t i=0;i<n;i++){
  auto&a=j[i];status[i]=1;
  if(!good||a.raw!=g->ref.stride||(a.ss!=g->src.stride&&a.ss!=2*g->src.stride)||(a.rs!=g->ref.stride&&a.rs!=2*g->ref.stride)||
   uint64_t(a.sw)*a.sh>256||(a.bw!=4&&a.bw!=8&&a.bw!=16&&a.bw!=32&&a.bw!=64)){++geometry;++rejected;continue;}
  r9me::Search q{0,0,a.ss,a.rs,a.raw,a.bw,a.bh,a.sw,a.sh,a.skip,a.initial_x,a.initial_y};
  if(!offset(g->src,a.src,q.so)||!offset(g->ref,a.ref,q.ro)||!r9me::valid(q,g->src.bytes,g->ref.bytes)){++bounds;++rejected;continue;}
  auto z=r9me::reference(g->src.base,g->ref.base,q);out[i]={z.sad,z.x,z.y};status[i]=0;++accepted;
  if(g->src.scale==4)++l0;else if(g->src.scale==2)++l1;else ++l2;
 }
 return 0;
}

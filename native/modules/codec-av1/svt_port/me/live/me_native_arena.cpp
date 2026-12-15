#include "me_native_arena.h"
#include "me_native_mapping.hpp"
#include <atomic>
#include <cstdio>
namespace{
std::atomic<uint64_t> groups{},jobs{},accepted{},rejected{},geometry{},bounds{},l0{},l1{},l2{};
struct Report{~Report(){if(groups)std::fprintf(stderr,"R9_HME_ARENA groups=%llu jobs=%llu mapped=%llu rejected=%llu geometry=%llu bounds=%llu l0=%llu l1=%llu l2=%llu\n",
 (unsigned long long)groups.load(),(unsigned long long)jobs.load(),(unsigned long long)accepted.load(),(unsigned long long)rejected.load(),(unsigned long long)geometry.load(),(unsigned long long)bounds.load(),(unsigned long long)l0.load(),(unsigned long long)l1.load(),(unsigned long long)l2.load());}} report;
}
extern "C" int r9_me_hme_mapped_v1(const R9HmeArenaGroupV1*g,const R9HmeV1*j,uint32_t n,R9HmeOutV1*out,int32_t*status){
 if(!g||!j||!out||!status||!n||n>16)return -1;
 ++groups;jobs+=n;
 for(uint32_t i=0;i<n;i++){
  status[i]=1;r9me::Search q{};int rc=r9svt::native_hme_descriptor(*g,j[i],q);
  if(rc){if(rc==1)++geometry;else ++bounds;++rejected;continue;}
  auto z=r9me::reference(g->src.base,g->ref.base,q);out[i]={z.sad,z.x,z.y};status[i]=0;++accepted;
  if(g->src.scale==4)++l0;else if(g->src.scale==2)++l1;else ++l2;
 }
 return 0;
}

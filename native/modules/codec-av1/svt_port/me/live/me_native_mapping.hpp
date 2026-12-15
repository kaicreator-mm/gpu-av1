#pragma once
#include "me_native_arena.h"
#include "me_contract.hpp"
#include "fullpel_contract.hpp"
namespace r9svt {
inline bool native_arena_valid(const R9ArenaV1&a){
 return a.base&&a.descriptor&&a.bytes&&a.bytes<=UINT32_MAX&&a.stride&&a.width&&a.height&&a.stride>=a.width&&
 a.bytes>=uint64_t(a.stride)*a.height&&a.bit_depth==8&&!a.packed&&(a.scale==1||a.scale==2||a.scale==4);
}
inline bool native_offset(const R9ArenaV1&a,const uint8_t*p,uint32_t&out){
 auto b=reinterpret_cast<uintptr_t>(a.base),v=reinterpret_cast<uintptr_t>(p);
 if(v<b||v-b>=a.bytes||v-b>UINT32_MAX)return false;
 out=uint32_t(v-b);return true;
}
inline bool native_group_valid(const R9HmeArenaGroupV1&g){
 return native_arena_valid(g.src)&&native_arena_valid(g.ref)&&g.src.picture==g.owner_picture&&g.src.scale==g.ref.scale&&g.src.width==g.ref.width&&g.src.height==g.ref.height&&g.list<2;
}
// 0 accepted, 1 geometry/scope, 2 bounds.
inline int native_hme_descriptor(const R9HmeArenaGroupV1&g,const R9HmeV1&a,r9me::Search&q){
 if(!native_group_valid(g)||a.raw!=g.ref.stride||(a.ss!=g.src.stride&&a.ss!=2*g.src.stride)||(a.rs!=g.ref.stride&&a.rs!=2*g.ref.stride)||
   uint64_t(a.sw)*a.sh>256||(a.bw!=4&&a.bw!=8&&a.bw!=16&&a.bw!=32&&a.bw!=64))return 1;
 q={0,0,a.ss,a.rs,a.raw,a.bw,a.bh,a.sw,a.sh,a.skip,a.initial_x,a.initial_y};
 if(!native_offset(g.src,a.src,q.so)||!native_offset(g.ref,a.ref,q.ro)||!r9me::valid(q,g.src.bytes,g.ref.bytes))return 2;
 return 0;
}
inline bool native_fullpel_descriptor(const R9HmeArenaGroupV1&g,const R9FullpelV1&a,r9full::Search&q){
 if(!native_group_valid(g)||g.src.scale!=1||a.ss!=g.src.stride||a.rs!=g.ref.stride)return false;
 q={0,0,a.ss,a.rs,a.sw,a.sh,a.sub,a.ox,a.oy};
 return native_offset(g.src,a.src,q.so)&&native_offset(g.ref,a.ref,q.ro)&&r9full::valid(q,g.src.bytes,g.ref.bytes);
}

}

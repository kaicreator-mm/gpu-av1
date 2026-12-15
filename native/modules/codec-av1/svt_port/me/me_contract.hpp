#pragma once
// R9 B01 shared host/device ABI. Offsets refer to versioned source/reference arenas.
// No host pointers, no context ownership transfer. Caller retains the arenas until completion.
#include <stdint.h>
namespace r9me {
struct Search {
    uint32_t so, ro, ss, rs, raw, bw, bh, sw, sh, skip;
    int32_t initial_x, initial_y;
};
struct Result { uint32_t sad; int32_t x,y; };
static_assert(sizeof(Search)==48 && sizeof(Result)==12,"ME ABI");
constexpr uint32_t no_sad=0xffffffu;
constexpr uint32_t max_dimension=64, max_window=512;
// Descriptor validation before either device launch or reference evaluation.
// Guard four-byte aligned packed loads (including the right-hand word).
inline bool valid(const Search& q,uint64_t src_bytes,uint64_t ref_bytes) {
    if(!q.bw||q.bw>max_dimension||!q.bh||q.bh>max_dimension||
       !q.sw||q.sw>max_window||!q.sh||q.sh>max_window||q.skip>1||
       q.ss<q.bw||q.rs<q.bw||q.raw<q.bw||
       q.initial_x<-32768||q.initial_x>32767||q.initial_y<-32768||q.initial_y>32767) return false;
    uint64_t s=uint64_t(q.so)+uint64_t(q.bh-1)*q.ss+q.bw;
    uint64_t r=uint64_t(q.ro)+uint64_t(q.sh-1)*q.raw+uint64_t(q.bh-1)*q.rs+q.sw+q.bw-1;
    return s+7<=src_bytes&&r+7<=ref_bytes&&s+7<=UINT32_MAX&&r+7<=UINT32_MAX;
}
inline bool skip_row(const Search& q,uint32_t y) {return q.bw==16&&q.bh<=16&&q.skip&&!(y&1);}
inline Result reference(const uint8_t* src,const uint8_t* ref,const Search& q) {
    Result best{no_sad,q.initial_x,q.initial_y};
    for(uint32_t y=0;y<q.sh;++y) {
        if(skip_row(q,y))continue;
        for(uint32_t x=0;x<q.sw;++x){
            uint32_t sad=0;
            for(uint32_t b=0;b<q.bh;++b)for(uint32_t a=0;a<q.bw;++a){
                int d=int(src[q.so+b*q.ss+a])-int(ref[q.ro+y*q.raw+x+b*q.rs+a]);sad+=d<0?-d:d;
            }
            if(sad<best.sad)best={sad,int32_t(x),int32_t(y)};
        }
    }
    return best;
}
} // namespace r9me

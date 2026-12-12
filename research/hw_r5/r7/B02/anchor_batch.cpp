// CPU-only bounded batch ABI for immutable R6 anchor plans.
// Each item owns its nonoverlapping buffers until return; no shared scratch.
// Group by exact quantizer and block size. Do not batch dependent references.
#include <cstddef>
#include <cstdint>
extern "C" int r6_anchor_inter(const void*,int,int,const uint8_t*,const uint8_t*,const int*,int,int*,int64_t*,uint8_t*,int*) noexcept;
extern "C" {
struct R7AnchorItem {
    const uint8_t* source;
    const uint8_t* prediction;
    const int* pairs;
    int pair_count;
    int* chosen;
    int64_t* sse;
    uint8_t* reconstruction;
    int* ac;
};
int r7_anchor_batch(const void* plan,int n,int q,const R7AnchorItem* items,std::size_t count,int* statuses) noexcept {
    if(!plan||!items||!statuses||count==0||count>64||(n!=16&&n!=32&&n!=64)||q<128||q>240||q%16)return 1;
    for(std::size_t i=0;i<count;++i){
        const auto& x=items[i];
        statuses[i]=r6_anchor_inter(plan,n,q,x.source,x.prediction,x.pairs,x.pair_count,x.chosen,x.sse,x.reconstruction,x.ac);
    }
    return 0; // individual status is mandatory; not an aggregate success claim
}
}

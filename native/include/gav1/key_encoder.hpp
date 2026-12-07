#pragma once
#include "gav1/data.h"
#include <cstdint>
#include <span>
#include <vector>
namespace gav1 {
// Scoped real key-frame vertical slice. Algorithms from existing native
// library; no reference interpreter at execution. One visible YUV420 frame.
struct KeyOutput {
    std::vector<uint8_t> packet,visible_recon,tile;
    std::vector<uint8_t> proposals; // optional candidate admission identities
    std::vector<uint8_t> canonical; // selected syntax + SB trial decisions
    uint64_t candidates{},ac{},sb{};
};
KeyOutput encode_key(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* algorithm_library,bool diagnostics=true);
}

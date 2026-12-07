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
    uint64_t motion_selected{},motion_tested{};
    std::vector<uint8_t> motion; // diagnostic per-SB search/selection records
    uint64_t prepared{},conditional{},reused{},runtime_jobs{},runtime_peak{},runtime_bytes{},registered_bytes{},peak_payload{};
};
KeyOutput encode_key(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* algorithm_library,bool diagnostics=true,bool retain_recon=false);
// Explicit fixed GLOBALMV diagnostic strategy (not full N03 motion search).
// Explicit integer-motion SB64 strategy, independent of fixed GLOBALMV.
// Same residual TX portfolio, single LAST, bounded even pixel offsets.
KeyOutput encode_motion_p(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> previous_visible_recon,const char* algorithm_library,bool diagnostics=true);
KeyOutput encode_global_p(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> previous_visible_recon,const char* algorithm_library,bool diagnostics=true,bool continuous=true);
}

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
    uint64_t prepared{},conditional{},reused{},runtime_jobs{},runtime_peak{},runtime_bytes{},registered_bytes{},peak_payload{};
};
KeyOutput encode_key(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* algorithm_library,bool diagnostics=true,bool retain_recon=false);
// Explicit fixed GLOBALMV diagnostic strategy (not full N03 motion search).
KeyOutput encode_global_p(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> previous_visible_recon,const char* algorithm_library,bool diagnostics=true,bool continuous=true);
// Isolated research-only witness, not public C Session ABI.
struct L2ProbeReport {uint64_t groups{},candidates{},h2d{},d2h{},device_bytes{},pinned_bytes{},scratch{};bool context_destroyed{};};
KeyOutput encode_global_p_l2_probe(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> reference,const char* algorithm_library,const char* cubin,L2ProbeReport&);

struct L2RetainReport {
    uint64_t groups{},candidates{},gathered{},committed{},gather_bytes{},pressure{},bad_select{},live_close{},
        frame_h2d{},summary_d2h{},h2d{},d2h{},device_bytes{},pinned_bytes{},scratch{},peak_reserved{};
    bool context_destroyed{};
};
KeyOutput encode_global_p_l2_retained(uint32_t w,uint32_t h,std::span<const uint8_t> input,
    std::span<const uint8_t> reference,const char* algorithm_library,const char* cubin,L2RetainReport&);

}

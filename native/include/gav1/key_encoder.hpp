#pragma once
#include "gav1/data.h"
#include <cstdint>
#include <array>
#include <functional>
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
    uint64_t declared_created{},declared_retired{},declared_peak_live{},declared_peak_payload{};
    uint64_t prepared{},conditional{},reused{},runtime_jobs{},runtime_peak{},runtime_bytes{},registered_bytes{},peak_payload{};
};
KeyOutput encode_key(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* algorithm_library,bool diagnostics=true,bool retain_recon=false);
// Explicit fixed GLOBALMV diagnostic strategy (not full N03 motion search).
KeyOutput encode_global_p(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> previous_visible_recon,const char* algorithm_library,bool diagnostics=true,bool continuous=true);
 // Internal synchronous codec seam. The runner borrows work and immutable
 // frame extents for one sealed <=4-SB frontier; must not retain callbacks.
enum class InterStage:uint8_t {numeric,rd_context,intra_rd,entropy,packet,reconstruction,publication};
struct InterStageTask {
    uint64_t id,ordinal;
    InterStage stage;
    uint32_t items;
    std::function<void()> run;
};
struct InterFrontier {
    std::array<size_t,3> source_bytes,reference_bytes;
    std::span<const InterStageTask> tasks;
    bool finalization{}; // frame owner has sealed all raster work
};
using InterFrontierRunner=std::function<void(const InterFrontier&)>;
KeyOutput encode_key_declared(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* algorithm_library,const InterFrontierRunner&,bool diagnostics=true);
KeyOutput encode_global_p_declared(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> reference,const char* algorithm_library,const InterFrontierRunner&,bool diagnostics=true);
}

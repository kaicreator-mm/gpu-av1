#pragma once
#include "gav1/cpu_raster.hpp"
namespace gav1 {
struct MixedRasterReceipt {CpuWindowReceipt rd;uint64_t numeric_bodies{};};
// Explicit serial phase boundary, not nested physical admission. The
// actual numeric callbacks consume generated inverse subplans and return
// completely before the generated RD-only plan is admitted.
MixedRasterReceipt execute_mixed_raster(const hetero::SemanticWindow&,const InterFrontier&,
    std::span<const hetero::Id>,const hetero::HostSnapshot&,const hetero::ResourceProfile&);
}

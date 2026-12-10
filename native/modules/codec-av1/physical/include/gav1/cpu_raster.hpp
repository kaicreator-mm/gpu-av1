#pragma once
#include "gav1/inter_semantic.hpp"
#include "hetero/generated_execution.hpp"
namespace gav1 {
struct CpuWindowReceipt {
    hetero::Id generation{};
    uint64_t computes{},ordered_receipts{},proofs{},retired_leases{},resident_bytes{},estimated_ns{},wall_ns{},certificates{},normative_commits{},identity_verified{};
};
// Actual synchronous owner CPU raster provider, not worker-thread dispatch.
// The rest of the GOP has explicit V01 host phases, not silent fallback.
// Fault in split mode follows actual P RD selection, before normative commit.
CpuWindowReceipt execute_cpu_raster(const hetero::SemanticWindow&,const InterFrontier&,
    std::span<const hetero::Id>,const hetero::HostSnapshot&,const hetero::ResourceProfile&,bool inject_fault=false);
}

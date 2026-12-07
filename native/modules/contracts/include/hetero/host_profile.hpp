#pragma once
#include "hetero/contracts.hpp"
#include <string>
namespace hetero {
struct CpuLane {int logical{},package{-1},core{-1};};
struct HostSnapshot {
    Id generation{};
    std::vector<CpuLane> lanes;
    uint64_t available_bytes{},memory_limit_headroom{},cpu_quota_lanes{};
    bool memory_available_known{},memory_limit_known{},quota_known{},topology_known{};
    bool avx2{},avx512f{};
    uint64_t swap_in{},swap_out{};
    bool swap_counters_known{};
};
// Caller supplies authority, not a fixed allocation. Host/pinned budget
// and CPU lanes derived from actual pressure/affinity; GPU stays denied.
struct HostPolicy {
    Credits ceilings{};
    uint64_t reserve_bytes{};
    bool allow_smt{};
};
HostSnapshot discover_host(Id generation);
ResourceProfile admit_host(const HostSnapshot&,const HostPolicy&);
bool swap_quiet(const HostSnapshot& before,const HostSnapshot& after) noexcept;
}

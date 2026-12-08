#pragma once
#include "hetero/graph_provider_seam.hpp"
#include "hetero/planner.hpp"

namespace hetero {
// A bounded planning-boundary lookup, not a profiler or resource authority.
// Trusted evidence records are resolved by the caller from verified manifests.
// Historical observations alone never receive current-measured status.
enum class CostCurrentness:uint8_t {historical,qualified,invalid};
enum class CostWindowKind:uint8_t {route_service,transfer_event,transfer_host,owner_cpu,whole_graph};
enum class CostUse:uint8_t {calibration,holdout};
struct ScopedCostRecord {
    MeasuredCostEvidence evidence;
    Id qualification{},snapshot{},dataset{};
    CostCurrentness currentness=CostCurrentness::historical;
    CostWindowKind window_kind{};
    CostUse use{};
};
struct CostQuery {
    CostEvidenceKey key;
    Id snapshot{},qualification{},calibration_dataset{};
    CostWindowKind window_kind{};
};
struct ConservativeCost {
    CostEvidenceKey key;
    Id snapshot{},policy{};
    CostWindowKind window_kind{};
    uint64_t upper_ns{};
};
enum class CostResolution:uint8_t {measured,conservative,unknown,ambiguous,invalid};
struct ResolvedCost {
    CostResolution status=CostResolution::unknown;
    Cost planner{};
    Id receipt{},window{},policy{};
    uint64_t center_ns{},lower_ns{},upper_ns{},samples{};
};
ResolvedCost resolve_cost(const CostQuery&,std::span<const ScopedCostRecord>,
                          std::span<const ConservativeCost> fallback={}) noexcept;
// Current frontier adapters. A caller must construct the query from its
// trusted exact implementation/toolchain/workload registration. These
// checks prevent a scoped record from being used for a different task,
// device, link or hardware snapshot. They do not qualify raw evidence.
// Compute work_units is the complete submitted semantic work extent.
// Transfer is one whole host-observed copy; a batch/event duration is
// not divided into a fabricated per-copy latency.
ResolvedCost resolve_compute_cost(const CostQuery&,const HardwareProfileView&,
    const TaskDeclaration&,const Capability&,std::span<const RegisteredVariant>,
    std::span<const ScopedCostRecord>,std::span<const ConservativeCost> fallback={}) noexcept;
ResolvedCost resolve_transfer_cost(const CostQuery&,const HardwareProfileView&,
    Id link,uint64_t bytes,std::span<const ScopedCostRecord>,
    std::span<const ConservativeCost> fallback={}) noexcept;
// Control/competition is contextual evidence, not additive per-task cost.
// Preserve its estimates and provenance but never emit a Planner Cost.
ResolvedCost resolve_context_cost(const CostQuery&,const HardwareProfileView&,
    std::span<const ScopedCostRecord>,std::span<const ConservativeCost> fallback={}) noexcept;
// Holdout is evaluation-only, not training data. Compare exact scope,
// measurement window meaning and distinct dataset identities.
bool independent_holdout(const ScopedCostRecord& calibration,
                         const ScopedCostRecord& evaluation) noexcept;
}

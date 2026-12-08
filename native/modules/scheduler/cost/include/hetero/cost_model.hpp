#pragma once
#include "hetero/hardware_profile.hpp"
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
// Holdout is evaluation-only, not training data. Compare exact scope,
// measurement window meaning and distinct dataset identities.
bool independent_holdout(const ScopedCostRecord& calibration,
                         const ScopedCostRecord& evaluation) noexcept;
}

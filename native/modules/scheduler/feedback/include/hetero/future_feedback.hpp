#pragma once
#include "hetero/physical_graph.hpp"
#include "hetero/device_plan.hpp"
namespace hetero {
// New sealed frontier only. Exact pressure identity is caller supplied
// from trusted scope registration, not a measured-cost qualification.
struct FuturePolicy {
    Id pressure{},cost_version{};
    size_t epoch_tasks{};
    std::span<const RouteCostQuery> queries;
    std::span<const TransferCostQuery> copies;
    std::span<const CommitCostQuery> commit_queries;
    std::span<const ScopedCostRecord> records;
    std::span<const ConservativeCost> fallback;
};
struct FutureInput {
    std::span<const RegisteredVariant> variants;
    std::span<const InitialReplica> replicas;
    std::span<const RegisteredCommit> commits;
    PlanLimits limits{};
    uint64_t control_bytes{};
};
enum class FutureDecision:uint8_t {baseline,improved,unknown_candidate,hysteresis,budget};
// Host owner-observed admission-to-final-proof, never device service time
// or a qualified measured record. Preserve the exact resolved query.
struct ScopedFutureObservation {CostQuery query;size_t step{};uint64_t elapsed_ns{};};
struct FutureReceipt {
    Id window{},cost_version{},pressure{};
    size_t epoch_tasks{};
    FutureDecision decision{};
    uint64_t baseline_ns{},candidate_ns{};
    // Controller-only measured intervals, separate from native execution.
    uint64_t selection_ns{},binding_ns{},verification_ns{},control_reserved_bytes{};
    size_t plan_attempts{};
    DevicePlanStats execution;
    std::vector<DeviceObservation> observations;
    std::vector<ScopedFutureObservation> scoped;
};
// Experimental proposals only, using >=2 actual observations of the
// exact same key/snapshot/qualification/dataset/window. No extrapolation
// to another pressure, hardware, implementation or transfer extent.
// Existing O03 records remain authoritative. A doubled observed maximum
// is a finite research estimate, NOT a proven latency upper bound.
std::vector<ConservativeCost> propose_experimental_costs(const FutureReceipt&,const FuturePolicy&,Id policy);
using FutureBackend=std::function<std::unique_ptr<DevicePlanBackend>(const PhysicalResult&)>;
class FutureFeedbackSession final {
    Id last_window_{},last_cost_version_{};
    size_t remaining_;
    unsigned hysteresis_;
    bool busy_{},poisoned_{};
public:
    explicit FutureFeedbackSession(size_t replan_budget=4,unsigned hysteresis_percent=15);
    FutureFeedbackSession(const FutureFeedbackSession&)=delete;
    FutureFeedbackSession& operator=(const FutureFeedbackSession&)=delete;
    // Policy is fixed for the complete window. Every attempted window
    // consumes its ID; failures never publish a successful cost version.
    // Once backend construction begins, any exception latches this session
    // unusable: the existing execution seam cannot return a typed teardown
    // certificate on failure. No reset/retry; a separately authorized owner
    // may construct a fresh session only after externally established quiescence.
    FutureReceipt execute(Id window,const SemanticGraph&,const HardwareProfileView&,
        const FutureInput&,const FuturePolicy& baseline,const std::optional<FuturePolicy>& candidate,
        FutureBackend);
    bool poisoned()const noexcept{return poisoned_;}
    size_t remaining()const noexcept{return remaining_;}
    Id last_completed_cost_version()const noexcept{return last_cost_version_;}
};
}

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
struct FutureReceipt {
    Id window{},cost_version{},pressure{};
    size_t epoch_tasks{};
    FutureDecision decision{};
    uint64_t baseline_ns{},candidate_ns{};
    DevicePlanStats execution;
    std::vector<DeviceObservation> observations;
};
using FutureBackend=std::function<std::unique_ptr<DevicePlanBackend>(const PhysicalResult&)>;
class FutureFeedbackSession final {
    Id last_window_{},last_cost_version_{};
    size_t remaining_;
    unsigned hysteresis_;
    bool busy_{};
public:
    explicit FutureFeedbackSession(size_t replan_budget=4,unsigned hysteresis_percent=15);
    FutureFeedbackSession(const FutureFeedbackSession&)=delete;
    FutureFeedbackSession& operator=(const FutureFeedbackSession&)=delete;
    // Policy is fixed for the complete window. Every attempted window
    // consumes its ID; failures never publish a successful cost version.
    FutureReceipt execute(Id window,const SemanticGraph&,const HardwareProfileView&,
        const FutureInput&,const FuturePolicy& baseline,const std::optional<FuturePolicy>& candidate,
        FutureBackend);
    size_t remaining()const noexcept{return remaining_;}
    Id last_completed_cost_version()const noexcept{return last_cost_version_;}
};
}

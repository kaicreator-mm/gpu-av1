#pragma once
#include "hetero/logical_graph.hpp"
#include "hetero/cost_model.hpp"
#include <memory>

namespace hetero {
// The storage owner declares actual external replicas, not preferred routes.
// All version identities and lifetimes remain in the semantic graph.
struct InitialReplica {DataVersion version;Id storage{};};
struct RouteCostQuery {Id task{};CostQuery query;};
enum class PhysicalStatus:uint8_t {valid,bounds,invalid_input,no_baseline,unsupported_commit,no_cost,planner_rejected};
enum class RouteDecision:uint8_t {ineligible,missing_query,ambiguous_query,unresolved,usable};
struct PhysicalRouteTrace {
    Id task{},device{},implementation{};
    RouteDecision decision{};
    ResolvedCost cost;
    bool selected{};
};
struct TransferCostQuery {Id link{};uint64_t bytes{};CostQuery query;};
struct PhysicalTransferTrace {
    Id link{},from{},to{},engine{};
    uint64_t bytes{};
    RouteDecision decision{};
    ResolvedCost cost;
    bool selected{};
};
// Trusted commit callback registration; Planner's current execution
// seam supports one CPU commit device and a fixed one-lane envelope.
// Operation/implementation IDs describe the registered callback cost;
// actual normative commit still belongs to the existing runtime.
struct RegisteredCommit {Id domain{};Capability capability;};
struct CommitCostQuery {Id task{};CostQuery query;};
struct PhysicalCommitTrace {Id task{},domain{},device{},implementation{};RouteDecision decision{};ResolvedCost cost;bool selected{};};
// Immutable, owning snapshot of the lowered planner input. Borrowed
// views remain valid only while the owning shared_ptr remains alive.
// The executor subtracts the same separately reserved control envelope.
class PhysicalRequest final {
public:
    PhysicalRequest(const PlanRequest& reduced,const ResourceProfile& full,uint64_t control);
    PhysicalRequest(const PhysicalRequest&)=delete;
    PhysicalRequest& operator=(const PhysicalRequest&)=delete;
    PlanRequest planning_view()const &;
    PlanRequest execution_view()const &;
    PlanRequest planning_view()const &&=delete;
    PlanRequest execution_view()const &&=delete;
    uint64_t control_bytes()const noexcept{return control_;}
private:
    ResourceProfile reduced_,full_;
    Id commit_device_{};
    uint64_t control_{};
    PlanLimits limits_;
    std::vector<PlanDevice> devices_;
    std::vector<PlanStorage> storage_;
    std::vector<PlanLink> links_;
    std::vector<std::vector<Id>> locations_;
    std::vector<PlanData> data_;
    std::vector<std::vector<Dependency>> dependencies_;
    std::vector<std::vector<DataAccess>> accesses_;
    std::vector<std::vector<Variant>> variants_;
    std::vector<PlanTask> tasks_;
};
struct PhysicalResult {
    PhysicalStatus status=PhysicalStatus::invalid_input;
    ExecutionPlan plan;
    std::vector<PhysicalRouteTrace> routes;
    Id rejected_task{};
    std::vector<PhysicalTransferTrace> transfers;
    std::vector<PhysicalCommitTrace> commits;
    std::shared_ptr<const PhysicalRequest> request;
};
// Identity logical candidate with exact whole-version transfers and
// optional registered ordered commit. No grouped lowering yet.
PhysicalResult lower_baseline_with_commits(const SemanticGraph&,const HardwareProfileView&,
    std::span<const RegisteredVariant>,std::span<const InitialReplica>,
    std::span<const RouteCostQuery>,std::span<const TransferCostQuery>,
    std::span<const RegisteredCommit>,std::span<const CommitCostQuery>,
    std::span<const ScopedCostRecord>,std::span<const ConservativeCost>,PlanLimits limits={},uint64_t control_bytes=0);
// Compatibility wrapper: no registered ordered commits.
PhysicalResult lower_baseline(const SemanticGraph&,const HardwareProfileView&,
    std::span<const RegisteredVariant>,std::span<const InitialReplica>,
    std::span<const RouteCostQuery>,std::span<const TransferCostQuery>,
    std::span<const ScopedCostRecord>,std::span<const ConservativeCost>,PlanLimits limits={});
// Compatibility wrapper: resident-only, no transfer prices.
PhysicalResult lower_resident_baseline(const SemanticGraph&,const HardwareProfileView&,
    std::span<const RegisteredVariant>,std::span<const InitialReplica>,
    std::span<const RouteCostQuery>,std::span<const ScopedCostRecord>,
    std::span<const ConservativeCost>,PlanLimits limits={});
}

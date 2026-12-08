#pragma once
#include "hetero/physical_graph.hpp"
namespace hetero {
// Provider-owned binding of exact O02 certificate to an executable
// capability and aggregate work extent. No optimizer-created capability.
struct RegisteredGroupRoute {Id rule{},receipt{};Capability capability;uint64_t work_items{};};
enum class GroupPhysicalStatus:uint8_t {valid,invalid_certificate,unsupported_envelope,invalid_binding,invalid_contraction,planning_rejected};
struct GroupPhysicalResult {
    GroupPhysicalStatus status=GroupPhysicalStatus::invalid_certificate;
    Id rule{},representative{},receipt{},implementation{};
    GroupKind kind{};
    std::vector<WorkSlice> slices;
    std::vector<Id> members;
    std::vector<GroupOutput> outputs;
    PhysicalResult physical;
};
// Conservative single-group candidate. Original IDs map to one terminal
// group operation; no partial publication or retained/release synthesis.
GroupPhysicalResult lower_group_candidate(const SemanticGraph&,const LogicalGroup&,
    const HardwareProfileView&,std::span<const RegisteredVariant>,
    std::span<const RegisteredGroup>,std::span<const GroupImplementation>,
    std::span<const RegisteredGroupRoute>,std::span<const InitialReplica>,
    std::span<const RouteCostQuery>,const CostQuery& group_cost,
    std::span<const TransferCostQuery>,std::span<const RegisteredCommit>,
    std::span<const CommitCostQuery>,std::span<const ScopedCostRecord>,
    std::span<const ConservativeCost>,PlanLimits limits={},uint64_t control_bytes=0);
struct GroupCostQuery {Id rule{};CostQuery query;};
enum class CandidateDisposition:uint8_t {valid,missing_cost,ambiguous_cost,rejected};
struct PhysicalCandidateScore {
    Id rule{}; // 0 denotes identity baseline
    CandidateDisposition disposition=CandidateDisposition::rejected;
    PhysicalStatus physical_status=PhysicalStatus::invalid_input;
    GroupPhysicalStatus group_status=GroupPhysicalStatus::invalid_certificate;
    uint64_t estimated_ns{};
    size_t steps{},attempts{};
};
struct PhysicalSelection {
    LogicalStatus logical_status=LogicalStatus::invalid_graph;
    PhysicalResult baseline;
    std::vector<GroupPhysicalResult> groups;
    std::vector<PhysicalCandidateScore> scores;
    std::vector<LogicalRejection> logical_rejections;
    size_t omitted{};
    std::optional<Id> selected;
};
// Bounded enumeration, all estimates use the same scope/budget.
// Baseline wins an equal makespan; remaining ties use stable rule ID.
// This ranks estimated finite plans, not a global optimality proof.
PhysicalSelection select_physical_candidate(const SemanticGraph&,const HardwareProfileView&,
    std::span<const RegisteredVariant>,std::span<const RegisteredGroup>,
    std::span<const GroupImplementation>,std::span<const RegisteredGroupRoute>,
    std::span<const InitialReplica>,std::span<const RouteCostQuery>,
    std::span<const GroupCostQuery>,std::span<const TransferCostQuery>,
    std::span<const RegisteredCommit>,std::span<const CommitCostQuery>,
    std::span<const ScopedCostRecord>,std::span<const ConservativeCost>,
    PlanLimits limits={},uint64_t control_bytes=0,size_t max_groups=8);
}

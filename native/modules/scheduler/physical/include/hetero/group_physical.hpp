#pragma once
#include "hetero/physical_graph.hpp"
namespace hetero {
// Provider-owned binding of exact O02 certificate to an executable
// capability and aggregate work extent. No optimizer-created capability.
struct RegisteredGroupRoute {Id rule{},receipt{};Capability capability;uint64_t work_items{};};
enum class GroupPhysicalStatus:uint8_t {valid,invalid_certificate,unsupported_envelope,invalid_binding,invalid_contraction,planning_rejected};
struct GroupPhysicalResult {
    GroupPhysicalStatus status=GroupPhysicalStatus::invalid_certificate;
    Id rule{},representative{};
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
}

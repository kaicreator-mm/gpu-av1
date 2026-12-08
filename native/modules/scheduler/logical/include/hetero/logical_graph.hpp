#pragma once
#include "hetero/transform_mapping.hpp"

namespace hetero {
// Logical alternatives own their descriptors; no physical route chosen for
// unaffected tasks. The baseline is the original graph with eligible routes.
enum class LogicalStatus:uint8_t {valid,invalid_graph,no_baseline,bounds};
enum class CandidateReject:uint8_t {group,mapping,missing_implementation,ambiguous_implementation};
struct LogicalRejection {
    Id rule{};
    CandidateReject reason{};
    GroupStatus group_status{};
    MappingStatus mapping_status{};
};
struct LogicalGroup {
    Id rule{},provider_receipt{},implementation{};
    GroupKind kind{};
    std::vector<GroupMember> members;
    std::vector<WorkSlice> slices;
    std::vector<DataVersion> hidden;
    GroupEnvelope envelope;
    Credits charge;
    std::vector<SemanticEdge> boundary;
    std::vector<GroupOutput> outputs;
    // Single-group replacement over baseline, not executable dispatch.
    GroupProposal proposal()const noexcept {
        return {rule,kind,members,slices,hidden,envelope};
    }
    GroupImplementation mapping()const noexcept {
        return {rule,provider_receipt,implementation,outputs};
    }
};
// Validate an owned candidate at the consumer handoff against the current
// authoritative semantic graph, registry, hardware snapshot and envelope.
// This grants no runtime completion or resource reservation authority.
enum class LogicalHandoff:uint8_t {valid,group,mapping,derived_boundary,derived_charge};
LogicalHandoff validate_logical_group(const SemanticGraph&,const LogicalGroup&,
    const HardwareProfileView&,std::span<const RegisteredVariant>,
    std::span<const RegisteredGroup>,std::span<const GroupImplementation>);
struct LogicalAlternatives {
    LogicalStatus status=LogicalStatus::invalid_graph;
    std::optional<SemanticGraph> baseline;
    std::vector<LogicalGroup> alternatives;
    std::vector<LogicalRejection> rejected;
    Id unavailable_task{};
    size_t omitted{};
};
// max_attempts bounds verification work, not only accepted candidates.
// Registry entries beyond the attempt budget are explicitly unexamined.
// Registration authenticity is a trusted provider precondition.
LogicalAlternatives generate_logical_alternatives(const SemanticGraph&,
    const HardwareProfileView&,std::span<const RegisteredVariant>,
    std::span<const RegisteredGroup>,std::span<const GroupImplementation>,
    size_t max_attempts=32);
}

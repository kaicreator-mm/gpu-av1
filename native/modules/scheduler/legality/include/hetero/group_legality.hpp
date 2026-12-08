#pragma once
#include "hetero/rewrite_legality.hpp"

namespace hetero {
// A candidate groups existing logical work. It never rewrites the
// authoritative semantic graph or manufactures a completion event.
enum class GroupKind:uint8_t {batch,chain,split};
struct WorkSlice {
    uint64_t begin{},count{};
    auto operator<=>(const WorkSlice&)const=default;
};
struct GroupMember {Id task{};Capability route;};
struct GroupEnvelope {Credits work,retained,release;};
struct GroupProposal {
    Id rule{};
    GroupKind kind{};
    std::span<const GroupMember> members;
    std::span<const WorkSlice> slices;
    std::span<const DataVersion> hidden;
    GroupEnvelope envelope;
};
// Trusted, provider-owned registration, not supplied by optimizer.
// Exact source-node descriptors bind operation/access/extent/commit/variant
// semantics. The provider must certify the actual implementation and
// mapping of split slices / grouped outputs; flags alone are insufficient.
struct RegisteredGroup {
    Id rule{},provider_receipt{};
    GroupProposal exact;
    std::span<const SemanticNode> source_nodes;
    std::span<const DeclaredVersion> source_versions;
    Id hardware_identity{},snapshot{};
};
enum class GroupStatus:uint8_t {
    valid,bounds,graph,registration,member,capability,dependency,intermediate,coverage,envelope
};
struct GroupResult {
    GroupStatus status=GroupStatus::graph;
    Credits charge{};
    std::vector<SemanticEdge> boundary;
    explicit operator bool()const noexcept{return status==GroupStatus::valid;}
};
// Conservative single-group structural proof. No physical slot alias,
// early release, partial publication or overlapping group dispatch authorized.
// Runtime must independently bind the registered implementation, reserve
// aggregate live credits and obtain actual terminal reader proofs.
GroupResult verify_group(const SemanticGraph&,const GroupProposal&,
    const HardwareProfileView&,std::span<const RegisteredVariant>,
    std::span<const RegisteredGroup>);
// Same retained + release bound as existing CreditLedger; no reservation.
std::optional<Credits> group_charge(const GroupEnvelope&,const Credits& caps) noexcept;
}

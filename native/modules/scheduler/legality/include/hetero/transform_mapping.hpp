#pragma once
#include "hetero/group_legality.hpp"
namespace hetero {
// Explicit output mapping for a registered grouped implementation.
// member = original task identity, part = zero except split partition.
// These ranges describe a private group result, NOT partial publication.
struct GroupOutput {
    Id member{};
    size_t part{};
    DataVersion version{};
    uint64_t offset{},bytes{};
    auto operator<=>(const GroupOutput&)const=default;
};
struct GroupImplementation {
    Id rule{},provider_receipt{},implementation{};
    std::span<const GroupOutput> outputs;
};
enum class MappingStatus:uint8_t {valid,group,registration,coverage};
MappingStatus verify_group_outputs(const SemanticGraph&,const GroupProposal&,
    const HardwareProfileView&,std::span<const RegisteredVariant>,
    std::span<const RegisteredGroup>,const GroupImplementation&,
    std::span<const GroupImplementation> trusted);

// Whole-slot reuse only. Caller supplies provider-owned allocation identity
// and exact byte extent. Unknown physical aliases are NOT supported.
// Returned predecessors require real terminal proofs before overwrite;
// no static result grants access to backing or completes an operation.
struct SlotBinding {
    Id allocation{},storage{};
    uint64_t offset{},bytes{};
    DataVersion version{};
};
enum class ReuseStatus:uint8_t {valid,graph,binding,version,observable,order};
struct ReuseResult {
    ReuseStatus status=ReuseStatus::graph;
    Id next_writer{};
    std::vector<Id> terminal_predecessors;
    explicit operator bool()const noexcept{return status==ReuseStatus::valid;}
};
ReuseResult verify_slot_reuse(const SemanticGraph&,const SlotBinding& old_binding,
    const SlotBinding& next_binding);
}

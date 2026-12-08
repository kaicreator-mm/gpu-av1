#pragma once
#include "hetero/graph_declaration.hpp"
#include "hetero/hardware_profile.hpp"

namespace hetero {
// Versioned planning seam. These are declarations of provider behavior,
// not events or proofs. Only existing runtime Operation/CompletionProof
// and actual provider reader events can authorize publication/release.
inline constexpr uint32_t graph_provider_seam_version=1;
enum class ReaderProofMode:uint8_t {terminal,separate_provider_event};
struct RegisteredVariant {
    Capability capability;
    VariantRequirements requirements;
    ReaderProofMode reader_proof=ReaderProofMode::terminal;
};
inline bool same_capability(const Capability& a,const Capability& b) noexcept {
    return a.operation==b.operation&&a.implementation==b.implementation&&
        a.equivalence==b.equivalence&&a.device==b.device&&a.kind==b.kind&&
        a.min_items==b.min_items&&a.max_items==b.max_items&&a.split==b.split&&
        a.batch==b.batch&&a.fuse==b.fuse&&a.resources==b.resources;
}
enum class VariantAdmission:uint8_t {eligible,invalid_declaration,unregistered,ambiguous,
    incompatible_registration,unsupported_phase,unavailable};
// Registry is a borrowed view of provider-advertised capabilities. A
// caller cannot use a task-local capability to invent a registered
// implementation or relax its requirements/charge. No silent fallback.
inline VariantAdmission admit_variant(const HardwareProfileView& profile,
        const TaskDeclaration& task,const Capability& candidate,
        std::span<const RegisteredVariant> registry) noexcept {
    using A=VariantAdmission;
    if(registry.size()>4096||task.capabilities.size()>8||!valid_task(task.semantic)||
       !task.equivalence||candidate.operation!=task.semantic.operation||
       candidate.equivalence!=task.equivalence||
       std::none_of(task.capabilities.begin(),task.capabilities.end(),
           [&](const auto& c){return same_capability(c,candidate);}))return A::invalid_declaration;
    const RegisteredVariant* found=nullptr;
    for(const auto& r:registry){
        const auto& c=r.capability;
        if(c.operation==candidate.operation&&c.device==candidate.device&&
           c.implementation==candidate.implementation){
            if(found)return A::ambiguous;
            found=&r;
        }
    }
    if(!found)return A::unregistered;
    if(!same_capability(found->capability,candidate))return A::incompatible_registration;
    // First seam supports terminal proof only. A separate real reader
    // event must be explicitly implemented and qualified by E01/O02,
    // not enabled merely by setting a metadata flag.
    if(found->reader_proof!=ReaderProofMode::terminal)return A::unsupported_phase;
    return profile_eligible(profile,task.semantic,candidate,found->requirements)?A::eligible:A::unavailable;
}
// Semantic dependency kinds already exist in contracts.hpp:
// computed = provider completion; published = value available to readers;
// committed = observable ordered commit (or terminal if no separate commit).
// Retirement requires actual reader proofs plus seal/commit, as enforced
// by VersionLifetime/CreditLedger. No new event identity is synthesized.
// A finite consumer may retire the backing storage of an observable
// RESULT only after its separate observable commit has consumed it.
// DeclaredVersion.observable refers to a version itself that must persist;
// a commit callback can observe ephemeral task data before retirement.
}

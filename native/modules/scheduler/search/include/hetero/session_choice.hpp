#pragma once
#include "hetero/strategy_search.hpp"
#include <array>
namespace hetero {
// Caller-owned exact context identity; registry and receipt verification
// are upstream duties. No raw timing or synthetic cost grants authority.
struct SessionScope {
    Id hardware{},provider{},toolchain{},workload{},pressure{},protocol{};
    size_t windows{};
    bool operator==(const SessionScope&)const=default;
};
struct SessionEvidence {
    SessionScope scope;
    Id calibration_receipt{},holdout_receipt{},calibration_dataset{},holdout_dataset{};
    // Paired whole-workload ratios in millionths, rounded upward.
    std::array<uint32_t,3> calibration{},holdout{};
};
enum class SessionChoice:uint8_t {hold,cold,context_module};
enum class SessionReason:uint8_t {invalid_scope,owner_unavailable,pressure,unknown,ambiguous,negative,matched};
struct SessionAdmission {
    bool lease{},quiescent_owner{},context_capability{},allow_retention{};
    uint64_t reserved_bytes{},available_bytes{};
};
struct SessionDecision {SessionChoice choice=SessionChoice::hold;SessionReason reason=SessionReason::invalid_scope;Id receipt{};};
// Selection is advisory; no new resource reservation or proof authority.
// Exact context only; unknown evidence selects cold, unsafe owner HOLD.
SessionDecision choose_session(const SessionScope&,const SessionAdmission&,std::span<const SessionEvidence>)noexcept;
// Owner lifecycle only, separate from E02 cost/feedback and checked
// executor. A failed window can never publish a seal or admit another.
struct SessionSeal {Credits terminal{};uint64_t proofs{},completed_steps{},retired{};};
class SealedSessionGuard {
    size_t limit_{},completed_{};
    Id active_{},last_{};
    bool poisoned_{},closed_{};
public:
    explicit SealedSessionGuard(size_t limit)noexcept:limit_(limit){}
    SealedSessionGuard(const SealedSessionGuard&)=delete;
    SealedSessionGuard& operator=(const SealedSessionGuard&)=delete;
    bool begin(Id)noexcept;
    bool seal(Id,const SessionSeal&,size_t expected_steps,size_t expected_replicas,bool owner_released,bool output_verified)noexcept;
    void fail()noexcept{poisoned_=true;active_=0;}
    bool close()noexcept;
    bool poisoned()const noexcept{return poisoned_;}
    size_t completed()const noexcept{return completed_;}
};
}

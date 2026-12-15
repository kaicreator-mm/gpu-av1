#pragma once
#include "hetero/device_plan.hpp"
#include "hetero/completion_signal.hpp"
#include "hetero/performance_monitor.hpp"
#include <functional>
namespace hetero {
// Bounded independent chains. A retained producer is paired with a
// sole release operation; only that operation may consume its version.
// Routes own physical backing until event destruction and shutdown.
struct MixedWork {
    Id id;
    Credits work,kept,release;
    std::optional<DataVersion> retained;
    std::function<bool()> available;
    std::function<std::unique_ptr<CompletionEvent>(const Operation&)> launch;
    std::function<std::unique_ptr<CompletionEvent>(const Operation&)> consume;
    // Owner consumes the completed host result before retiring credits.
    // Must not launch new operations or block on other frontier work.
    std::function<void()> finalize{};
};
struct MixedStats {
    uint64_t admitted{},completed{},proofs{},retired{},denials{},polls{},wait_ns{},wall_ns{},peak_active{};
    Credits peak{},terminal{};
    uint64_t poll_cpu_ns{},launch_cpu_ns{},consume_cpu_ns{},finalize_cpu_ns{},source_cpu_ns{};
    uint64_t cost_vetoes{},resource_parks{},resource_wakes{},blocked_peak{},route_changes{},alternative_peak{},policy_updates{},policy_denials{},updates_with_live{},policy_overcommitted{},injected_generations{},retired_generations{},live_injections{},descriptor_peak{},history_peak{};
    uint64_t checks{},dependency_edges{},ready_peak{},credit_denials{},availability_denials{},spin_ns{},sleep_calls{},parked_rounds{},notified_waits{},timeout_waits{},spin_budget_denials{},idle_samples{},idle_ema_ns{},adaptive_window_ns{};
};
// Input describes a finite frontier, not an arbitrary dependency graph.
// Callbacks must not block for other owner work. All physical pools
// are precharged externally; credits represent additional in-flight
// work/retained resources. No fallback or nested provider ledger.
enum class MixedPhase:uint8_t {submitted,produced,finished};
struct MixedEdge {Id from,to;MixedPhase phase;};
struct MixedQueueOptions {
    bool enabled{};
    std::span<const MixedEdge> edges{};
    // Opt-in: availability changes must be driven by this domain's submissions/proofs.
    bool wake_on_proof{};
    uint64_t device_spin_ns{};
    std::shared_ptr<CompletionSignal> completion_signal{};
    uint64_t notification_timeout_ns=100000;
    // Adapt short-poll window from observed owner-side no-progress gaps.
    // Budget is accumulated spin WALL time, not total owner thread CPU.
    bool adaptive_spin{};
    uint64_t spin_budget_permille=150;
    // Owner-side future admission envelope. Called at initial admission
    // and after proof progress, never changes existing tickets or backing.
    // A returned cap is absolute, bounded by the physical ledger caps.
    std::function<std::optional<Credits>(uint64_t,const Credits&)> future_caps{};
    // Streaming only. Park credit-blocked work until a deficient resource
    // can satisfy its charge. Availability failures remain proof-retried.
    bool park_resources{};
    bool prepared_cpu_to_device{};
    // Optional cost veto for an otherwise structurally eligible future
    // alternative. The physical admission path remains authoritative.
    std::function<bool(Id,const Credits&,const Credits&)> prefer_alternative{};
    PerformanceMonitor* monitor{}; // non-owning; owner lane 0
    bool bounded_wake{}; // fixed-route resource parking only
    // Bounded frontier only. A precharged session may reuse an idle ledger
    // identity domain across upload and reader waves. No second admission.
    CreditLedger* external_ledger{};
    // Called after successful finalize, before ticket retirement. Exact
    // provider proof, not a synthetic completion or availability signal.
    std::function<void(Id,const Operation&,const CompletionProof&)> final_proof{};

};
MixedStats execute_mixed_frontier(Credits caps,std::span<const MixedWork> work,bool serialized,MixedQueueOptions={});
// A generation is an atomic bounded graph fragment. IDs must increase
// across generations (not necessarily within one generation). Edges
// target the new fragment only; predecessors may be in it, live earlier
// fragments, or the last two retired fragments. Retired proof history
// is bounded; references outside it are rejected, never guessed complete.
struct MixedGeneration {
    std::vector<MixedWork> work;
    std::vector<MixedEdge> edges;
    // At most one device alternative per ordinary CPU task. Caller must
    // certify identical semantic output and conservative dependencies
    // for BOTH routes, with all physical backing already admitted.
    // Selection precedes admission; an admitted descriptor is immutable.
    std::vector<MixedWork> alternatives;
};
using MixedGenerationSource=std::function<std::optional<MixedGeneration>()>;
MixedStats execute_streaming_frontier(Credits caps,MixedGenerationSource source,bool serialized,
                                     MixedQueueOptions options={},size_t generations=2,size_t descriptors=256);

struct CompositeTrace {
    Id task{},device{},implementation{};
    uint64_t ready_ns{},admit_ns{},producer_proof_ns{},release_submit_ns{},final_proof_ns{},done_ns{};
};
struct PlannedFrontierOptions {
    std::function<bool()> abort_provider{};
    std::function<uint64_t()> cpu_epoch{};
    std::function<void(uint64_t)> wait_cpu{};
    bool trace{};
    DeviceObserver observe{};
    DeviceRouteSelector select{};
    bool prepared_alternatives{};
    bool explicit_transfers{};
};
struct PlannedFrontierStats {
    MixedStats execution;
    uint64_t planning_ns{},estimated_ns{},cpu_tasks{},cuda_tasks{};
    Credits resident{};
    std::vector<Id> route;
    std::vector<CompositeTrace> trace;
    uint64_t dependency_edges{},cpu_waits{},prepared_alternatives{},route_changes{},cross_storage_changes{};
    uint64_t transfers{},h2d{},d2h{},d2d{};
};
// Composite dependency-ordered chain placement: immutable pre-resident
// inputs only, output host consumption covered by the caller envelope.
// Reject transfers, commits, external writes and epochs rather
// than silently discard them. Resolver binds the exact chosen capability.
// Planner charge must equal max(work, kept+release) componentwise.
using MixedResolver=std::function<MixedWork(const PlanStep&)>;
PlannedFrontierStats execute_planned_frontier(const PlanRequest&,MixedResolver,bool serialized,PlannedFrontierOptions={});
}

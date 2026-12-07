#pragma once
#include "hetero/planner.hpp"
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
};
// Input describes a finite frontier, not an arbitrary dependency graph.
// Callbacks must not block for other owner work. All physical pools
// are precharged externally; credits represent additional in-flight
// work/retained resources. No fallback or nested provider ledger.
MixedStats execute_mixed_frontier(Credits caps,std::span<const MixedWork> work,bool serialized);
struct PlannedFrontierStats {
    MixedStats execution;
    uint64_t planning_ns{},estimated_ns{},cpu_tasks{},cuda_tasks{};
    Credits resident{};
    std::vector<Id> route;
};
// Composite independent chain placement: immutable pre-resident
// inputs only, output host consumption covered by the caller envelope.
// Reject transfers, commits, write/dependency edges and epochs rather
// than silently discard them. Resolver binds the exact chosen capability.
// Planner charge must equal max(work, kept+release) componentwise.
using MixedResolver=std::function<MixedWork(const PlanStep&)>;
PlannedFrontierStats execute_planned_frontier(const PlanRequest&,MixedResolver,bool serialized);
}

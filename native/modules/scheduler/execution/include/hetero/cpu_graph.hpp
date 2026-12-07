#pragma once
#include "hetero/planner.hpp"
#include "hetero/cpu_provider.hpp"
#include <functional>
namespace hetero {
// First neutral execution profile: one host storage, bounded
// epochs, one lane per compute. Fixed arena reserved before
// dispatch. Callback spans are borrowed only for the invocation.
struct GraphInput {DataVersion version;std::span<const std::byte> bytes;};
struct GraphAccess {
    DataVersion version;
    std::span<const std::byte> read;
    std::span<std::byte> write;
};
struct GraphImplementation {
    Id id;
    std::function<void(int,std::span<const GraphAccess>)> run;
};
enum class GraphExecution { epoch_barrier, rolling };
// A bounded retained producer and its sole release consumer. Both are
// non-commit compute tasks; normative commit may follow release on a
// different task. The fixed arena is separately precharged. Retained
// credits describe additional provider footprint, not arena bytes.
struct GraphRetention {Id producer,release;DataVersion version;Credits retained;};
using GraphCommit=std::function<void(Id,std::span<const GraphAccess>)>;
struct GraphStats {
    uint64_t computed{},committed{},proofs{},retired{},reader_releases{},
             credit_denials{},waits{},planning_ns{},wall_ns{},dispatch_ns{},
             copied_input_bytes{},resident_bytes{},peak_live{},
             epochs{},arena_bytes{},logical_version_bytes{},reused_bytes{},
             zeroed_output_bytes{},wait_ns{},retirement_ns{},
             alias_edges{},cross_epoch_launches{},early_retirements{},
             ready_wait_ns{},max_ready_wait_ns{},setup_ns{},
             retained_admitted{},retained_published{},retained_released{},
             release_priority_launches{},retained_denials{},peak_retained{};
    Credits peak_charged{};
    Credits terminal{};
    CpuStats provider{};
};
// The resource reservation covers provider stacks, descriptors and owner
// overhead; caller must supply an admitted envelope, not discovered RAM.
// No physical pinned/device allocation; no hidden fallback.
GraphStats execute_cpu_graph(PlanRequest request,uint64_t control_reservation,
    std::span<const GraphInput> inputs,std::vector<GraphImplementation> implementations,
    GraphCommit commit,GraphExecution mode=GraphExecution::epoch_barrier,
    std::span<const GraphRetention> retention={});
}

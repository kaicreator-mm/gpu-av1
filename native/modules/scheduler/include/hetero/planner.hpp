#pragma once
#include "hetero/contracts.hpp"
#include <string>
namespace hetero {
// Planner input is neutral, immutable and scoped to one bounded frontier.
// Cost provenance is explicit; measured does not mean universally valid.
enum class CostKind {unknown,conservative,measured};
struct Cost {uint64_t ns{};CostKind kind{CostKind::unknown};};
struct Variant {Capability capability;Cost cost;};
struct PlanTask {
    SemanticTask semantic;
    Id equivalence;
    std::span<const Variant> variants;
    Cost commit_cost; // required for a nonzero commit domain
};
struct PlanDevice {Id id;DeviceKind kind;Id storage;uint32_t lanes;};
// Storage capacity covers persistent version replicas; transient
// workspace is charged against the global admitted Credits.
struct PlanStorage {Id id;Location location;uint64_t bytes;};
struct PlanData {DataVersion version;uint64_t bytes;std::span<const Id> initial_locations;};
struct PlanLink {Id from,to,engine;uint64_t bytes_per_us,latency_ns;CostKind cost_kind;};
struct PlanLimits {size_t tasks=128,variants_per_task=8,steps=1024,attempts=4096,descriptors=4096;};
struct PlanRequest {
    ResourceProfile profile;
    Id commit_device;
    std::span<const PlanDevice> devices;
    std::span<const PlanStorage> storage;
    std::span<const PlanData> data;
    std::span<const PlanLink> links;
    std::span<const PlanTask> tasks;
    PlanLimits limits;
};
enum class StepKind {compute,transfer,commit};
struct PlanStep {
    StepKind kind;Id task,device,implementation;
    uint64_t start_ns,end_ns;
    Credits charge;
    std::vector<size_t> predecessors;
    DataVersion version{};Id from{},to{};uint64_t bytes{};
};
enum class PlanStatus {ok,invalid,no_legal_plan,budget_exhausted};
struct ExecutionPlan {
    PlanStatus status=PlanStatus::invalid;
    std::string reason;
    std::vector<PlanStep> steps;
    uint64_t estimated_ns{};
    Credits resident{};
    size_t attempts{};
};
// First bounded list scheduler. No eviction: all planned replicas count
// against the envelope for the whole frontier. Later lifetime-aware
// planning can relax this conservative bound, never silently exceed it.
ExecutionPlan generate_plan(const PlanRequest&);
}

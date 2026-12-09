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
// sealed_ephemeral is an explicit producer guarantee: no later frontier
// needs this version. Default retains it for future consumers.
struct PlanData {DataVersion version;uint64_t bytes;std::span<const Id> initial_locations;bool sealed_ephemeral{};};
struct PlanLink {
    Id from,to,engine;uint64_t bytes_per_us,latency_ns;CostKind cost_kind;
    // Exact whole-copy price, mutually exclusive with legacy rate model.
    // No interpolation or division of a measured transfer block.
    uint64_t exact_bytes{},exact_ns{};
};
// Task-owned placement preference; never overrides admission or proof.
enum class PlacementPolicy : uint8_t {earliest_finish, prefer_cuda, prefer_cpu, minimize_transfer};
struct PlanLimits {size_t tasks=128,variants_per_task=8,steps=1024,attempts=4096,descriptors=4096,epoch_tasks=0;PlacementPolicy placement=PlacementPolicy::earliest_finish;};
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
struct ReplicaRetirement {
    DataVersion version;Id storage;
    // Actual completion/commit proofs for all listed steps are required.
    // Planned timestamps alone never authorize retirement.
    std::vector<size_t> after;
    bool operator==(const ReplicaRetirement&)const=default;
};
// A new epoch may acquire its declared resident reservation only after
// all previous epoch steps have actually completed and the listed
// retirements have passed their proof checks. Timestamps are estimates.
struct PlanEpoch {
    size_t first_step{},end_step{}; // half-open
    Credits resident{};
    std::vector<std::pair<DataVersion,Id>> release;
    bool operator==(const PlanEpoch&)const=default;
};
struct ExecutionPlan {
    PlanStatus status=PlanStatus::invalid;
    std::string reason;
    std::vector<PlanStep> steps;
    uint64_t estimated_ns{};
    Credits resident{};
    size_t attempts{};
    std::vector<ReplicaRetirement> retirements;
    std::vector<PlanEpoch> epochs;
};
// Default: one conservative frontier. Opt-in epoch_tasks bounds the
// number of semantic tasks per epoch. Every epoch retains all its live
// replicas, and only sealed versions with no remaining semantic users
// are released at an explicit completion boundary. No time-based reuse.
ExecutionPlan generate_plan(const PlanRequest&);
}

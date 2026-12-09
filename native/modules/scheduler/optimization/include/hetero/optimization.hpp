#pragma once
#include "hetero/group_physical.hpp"
namespace hetero {
// Static rules never acquire runtime proof authority. The caller's
// provider registry remains the authority for registered transformations.
enum class OptimizationRule:uint8_t {redundant_publication,batch,chain,split,early_reader,reuse,prefetch,critical_path,wake};
enum class RuleDisposition:uint8_t {candidate,no_change,unsupported,protected_source,budget,invalid};
struct RuleDescriptor {OptimizationRule rule;bool implemented;};
std::span<const RuleDescriptor> optimization_registry() noexcept;
struct EdgeCertificate {
    SemanticEdge removed;
    SemanticEdge witness; // canonical data publication; never commit order
};
enum class EdgeRewriteStatus:uint8_t {valid,invalid_graph,bounds,invalid_certificate};
struct EdgeRewrite {
    EdgeRewriteStatus status=EdgeRewriteStatus::invalid_graph;
    std::optional<SemanticGraph> candidate;
    std::vector<EdgeCertificate> certificates;
    size_t protected_edges{},omitted{};
};
EdgeRewrite remove_redundant_publications(const SemanticGraph&,const HardwareProfileView&,
    std::span<const RegisteredVariant>,std::span<const RegisteredGroup> protected_groups={},size_t max_removals=64);
// Independently reconstruct the expected graph from the original and
// certificate; no supplied candidate edge or capability is trusted.
bool verify_edge_rewrite(const SemanticGraph&,const EdgeRewrite&,const HardwareProfileView&,
    std::span<const RegisteredVariant>,std::span<const RegisteredGroup> protected_groups={});
// Advisory dependency-only critical path of an already generated
// physical plan. Includes compute, transfer and commit durations.
// Does not model implicit lane/epoch contention or authorize dispatch.
struct StepPriority {size_t step{};uint64_t earliest_finish_ns{},remaining_ns{},slack_ns{};};
struct CriticalPathReport {
    bool valid{};
    uint64_t dependency_bound_ns{},estimated_ns{};
    std::vector<StepPriority> priorities;
    std::vector<size_t> critical_steps;
};
CriticalPathReport analyze_critical_path(const ExecutionPlan&);
struct OptimizationInput {
    std::span<const RegisteredVariant> variants;
    std::span<const RegisteredGroup> groups;
    std::span<const GroupImplementation> mappings;
    std::span<const RegisteredGroupRoute> bindings;
    std::span<const InitialReplica> replicas;
    std::span<const RouteCostQuery> queries;
    std::span<const GroupCostQuery> group_queries;
    std::span<const TransferCostQuery> copies;
    std::span<const RegisteredCommit> commits;
    std::span<const CommitCostQuery> commit_queries;
    std::span<const ScopedCostRecord> records;
    std::span<const ConservativeCost> fallback;
    PlanLimits limits{};
    uint64_t control_bytes{};
    size_t max_groups=8,max_removals=64;
};
struct OptimizationResult {
    PhysicalSelection registered;
    EdgeRewrite edges;
    std::optional<PhysicalResult> edge_plan;
    // Identity/group selection from G03 remains separate from the
    // edge-only candidate. No automatic composition of different rewrites.
    CriticalPathReport baseline_path,edge_path;
    bool select_edges{};
    RuleDisposition edge_disposition=RuleDisposition::invalid;
};
OptimizationResult optimize_frontier(const SemanticGraph&,const HardwareProfileView&,const OptimizationInput&);
// Bounded residency/window alternatives use the SAME semantic graph,
// registry, initial replicas and hard caps. Each pressure configuration
// supplies its own exact cost queries and evidence; no transferred price.
struct WindowCostScope {
    size_t epoch_tasks{};
    Id pressure{};
    std::span<const RouteCostQuery> queries;
    std::span<const TransferCostQuery> copies;
    std::span<const CommitCostQuery> commit_queries;
    std::span<const ScopedCostRecord> records;
    std::span<const ConservativeCost> fallback;
};
enum class WindowSearchStatus:uint8_t {valid,invalid,bounds,no_baseline};
// Optional caller-supplied maximum increases relative to the valid baseline.
// Not performance evidence. Default search retains its existing estimate order.
struct WindowGrowthBudget {
    uint64_t host_bytes{},device_bytes{},pinned_bytes{},transfer_bytes{},transfers{};
};
struct WindowCandidate {
    size_t epoch_tasks{};
    Id pressure{};
    PhysicalResult physical;
    uint64_t transfer_bytes{},transfers{};
    bool growth_rejected{};
};
struct WindowSearchResult {
    WindowSearchStatus status=WindowSearchStatus::invalid;
    std::vector<WindowCandidate> candidates;
    std::optional<size_t> selected;
};
// The first scope is the required baseline (common.limits.epoch_tasks).
// Common supplies registration, caps, replicas and control only, not prices.
// Identity lowering only; no implicit combination with group/edge rewrites.
WindowSearchResult choose_residency_window(const SemanticGraph&,const HardwareProfileView&,
    const OptimizationInput& common,std::span<const WindowCostScope>,
    std::optional<WindowGrowthBudget> growth={});
// Task-local objective, NOT a universal policy winner. Estimates are
// scoped research inputs; the selected owning plan still needs checked
// execution. All limits are additional to existing hard admission.
enum class WindowObjective:uint8_t {estimated_latency,device_residence,transfer_bytes,host_residence};
struct WindowGoal {
    WindowObjective objective;
    uint64_t max_estimated_ns=UINT64_MAX;
    uint64_t max_device_bytes=UINT64_MAX;
    uint64_t max_transfer_bytes=UINT64_MAX;
    uint64_t max_host_bytes=UINT64_MAX;
};
enum class WindowChoiceStatus:uint8_t {selected,no_match,invalid};
struct WindowChoice {
    WindowChoiceStatus status=WindowChoiceStatus::invalid;
    std::optional<size_t> index;
    size_t eligible{};
};
// Only ranks already legal candidates from a single search. No
// candidate exceeding the goal may be silently returned as a match.
// Baseline wins exact objective ties; stable candidate order otherwise.
WindowChoice select_window_for_goal(const WindowSearchResult&,const WindowGoal&);
}

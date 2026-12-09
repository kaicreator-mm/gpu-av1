#pragma once
#include "hetero/optimization.hpp"
namespace hetero {
// Only the explicit finite set of pressure scopes is examined. Each scope
// supplies its own route/group/copy/commit queries and exact evidence.
struct SearchScope {
    size_t epoch_tasks{};
    Id pressure{};
    std::span<const RouteCostQuery> queries;
    std::span<const GroupCostQuery> group_queries;
    std::span<const TransferCostQuery> copies;
    std::span<const CommitCostQuery> commit_queries;
    std::span<const ScopedCostRecord> records;
    std::span<const ConservativeCost> fallback;
};
enum class SearchObjective:uint8_t {estimated_latency,device_residence,host_residence,transfer_bytes};
struct SearchGoal {
    SearchObjective objective=SearchObjective::estimated_latency;
    uint64_t max_estimated_ns=UINT64_MAX,max_device_bytes=UINT64_MAX,
        max_host_bytes=UINT64_MAX,max_pinned_bytes=UINT64_MAX,max_transfer_bytes=UINT64_MAX,
        max_transfers=UINT64_MAX;
};
enum class SearchStatus:uint8_t {valid,invalid,bounds,no_baseline,no_match};
enum class SearchTransform:uint8_t {identity,certified_edges,registered_group};
enum class SearchDisposition:uint8_t {eligible,rejected,no_change,goal_excluded};
struct SearchMetrics {
    uint64_t estimated_ns{},device_bytes{},host_bytes{},pinned_bytes{},transfer_bytes{},transfers{};
};
struct SearchCandidate {
    size_t scope{};
    SearchTransform transform{};
    Id rule{};
    SearchDisposition disposition=SearchDisposition::rejected;
    SearchMetrics metrics{};
};
struct SearchScopeResult {
    size_t epoch_tasks{};
    Id pressure{};
    OptimizationResult optimization; // retains all certificates, rejections and owning physical requests
};
struct SearchPortfolio {
    SearchStatus status=SearchStatus::invalid;
    std::vector<SearchScopeResult> scopes;
    std::vector<SearchCandidate> candidates;
    std::vector<size_t> ranked,pareto;
    std::optional<size_t> selected;
    // Estimated candidates only. No measured qualification or dispatch authority.
    const PhysicalResult* physical(size_t index)const noexcept;
};
inline constexpr size_t search_max_scopes=4,search_max_groups=8,search_max_removals=64;
// Same canonical graph, registry, replicas, control reserve and hard caps.
// Only declared pressure/window and a single certified rewrite/group vary.
// First scope must be the common baseline window. No implicit composition
// of edge+group or multiple groups. Legal no-change is always retained.
// Query/evidence spans in common are ignored: scopes alone supply prices.
SearchPortfolio search_portfolio(const SemanticGraph&,const HardwareProfileView&,
    const OptimizationInput& common,std::span<const SearchScope>,const SearchGoal&);
}

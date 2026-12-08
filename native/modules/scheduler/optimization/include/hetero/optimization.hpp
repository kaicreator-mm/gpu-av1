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
    bool select_edges{};
    RuleDisposition edge_disposition=RuleDisposition::invalid;
};
OptimizationResult optimize_frontier(const SemanticGraph&,const HardwareProfileView&,const OptimizationInput&);
}

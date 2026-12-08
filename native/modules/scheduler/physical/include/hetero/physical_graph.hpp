#pragma once
#include "hetero/logical_graph.hpp"
#include "hetero/cost_model.hpp"

namespace hetero {
// The storage owner declares actual external replicas, not preferred routes.
// All version identities and lifetimes remain in the semantic graph.
struct InitialReplica {DataVersion version;Id storage{};};
struct RouteCostQuery {Id task{};CostQuery query;};
enum class PhysicalStatus:uint8_t {valid,bounds,invalid_input,no_baseline,unsupported_commit,no_cost,planner_rejected};
enum class RouteDecision:uint8_t {ineligible,missing_query,ambiguous_query,unresolved,usable};
struct PhysicalRouteTrace {
    Id task{},device{},implementation{};
    RouteDecision decision{};
    ResolvedCost cost;
    bool selected{};
};
struct TransferCostQuery {Id link{};uint64_t bytes{};CostQuery query;};
struct PhysicalTransferTrace {
    Id link{},from{},to{},engine{};
    uint64_t bytes{};
    RouteDecision decision{};
    ResolvedCost cost;
    bool selected{};
};
struct PhysicalResult {
    PhysicalStatus status=PhysicalStatus::invalid_input;
    ExecutionPlan plan;
    std::vector<PhysicalRouteTrace> routes;
    Id rejected_task{};
    std::vector<PhysicalTransferTrace> transfers;
};
// Identity logical candidate. Exact whole-version transfers only; no
// ordered commits or group lowering yet. Planner owns placement, global
// credits, explicit dependencies and retirement.
PhysicalResult lower_baseline(const SemanticGraph&,const HardwareProfileView&,
    std::span<const RegisteredVariant>,std::span<const InitialReplica>,
    std::span<const RouteCostQuery>,std::span<const TransferCostQuery>,
    std::span<const ScopedCostRecord>,std::span<const ConservativeCost>,PlanLimits limits={});
// Compatibility wrapper: resident-only, no transfer prices.
PhysicalResult lower_resident_baseline(const SemanticGraph&,const HardwareProfileView&,
    std::span<const RegisteredVariant>,std::span<const InitialReplica>,
    std::span<const RouteCostQuery>,std::span<const ScopedCostRecord>,
    std::span<const ConservativeCost>,PlanLimits limits={});
}

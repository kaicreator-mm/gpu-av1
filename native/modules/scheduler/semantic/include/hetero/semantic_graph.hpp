#pragma once
#include "hetero/graph_declaration.hpp"

namespace hetero {
// An owned finite semantic frontier. No physical device/slot is selected.
// Preserve explicit phase edges and data dependencies separately from
// ordered commit constraints; commit ordering is not a compute wait.
enum class SemanticEdgeOrigin:uint8_t {explicit_dependency,data_publication,commit_order};
struct SemanticEdge {
    Id from{},to{};
    DependencyKind phase{};
    SemanticEdgeOrigin origin{};
    std::optional<DataVersion> version;
    auto operator<=>(const SemanticEdge&)const=default;
};
struct SemanticNode {
    Id task{},operation{},commit_domain{},sequence{},equivalence{};
    uint64_t work_items{};
    std::vector<Dependency> dependencies;
    std::vector<DataAccess> accesses;
    std::vector<Capability> capabilities;
    TaskDeclaration declaration()const noexcept {
        return {{task,operation,commit_domain,sequence,dependencies,accesses,work_items},equivalence,capabilities};
    }
};
struct SemanticGraph {
    std::vector<DeclaredVersion> versions;
    std::vector<VersionAlias> aliases;
    std::vector<SemanticNode> nodes; // sorted by stable task ID
    std::vector<SemanticEdge> edges; // canonical typed precedence
    std::vector<Id> topological_order; // conservative union, NOT a dispatch policy
};
struct SemanticGeneration {
    DeclarationStatus status=DeclarationStatus::bounds;
    std::optional<SemanticGraph> graph;
};
SemanticGeneration generate_semantic_graph(const GraphDeclarationView&);
}

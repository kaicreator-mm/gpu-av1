#pragma once
#include "hetero/semantic_graph.hpp"
#include "hetero/graph_provider_seam.hpp"

namespace hetero {
// First bounded rewrite class: preserve tasks and versions, change only
// a conservative linearization or narrow exact registered alternatives.
// This verifies static legality, NOT an execution or retirement proof.
enum class RewriteStatus:uint8_t {valid,bounds,invalid_graph,edge,order,version,alias,task,capability};
struct RewriteResult {
    RewriteStatus status{};
    Id subject{};
    explicit operator bool()const noexcept{return status==RewriteStatus::valid;}
};
RewriteResult verify_identity_rewrite(const SemanticGraph& original,
    const SemanticGraph& candidate,const HardwareProfileView&,
    std::span<const RegisteredVariant>);
}

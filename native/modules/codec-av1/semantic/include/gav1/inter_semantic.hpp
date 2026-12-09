#pragma once
#include "gav1/key_encoder.hpp"
#include "hetero/semantic_graph.hpp"
namespace gav1 {
// Codec-specific producer. Opaque PreparedSB and mutable RD state are
// ordered by explicit dependencies; not yet physical data bindings.
hetero::SemanticGeneration declare_inter_frontier(hetero::Id session,const InterFrontier&);
}

#pragma once
#include "hetero/semantic_window.hpp"
#include <array>

namespace gav1::r5 {
// Separate operation/equivalence namespace from R4 7101..7108. Only this
// bounded new-strategy seam is supported here; legacy VersionedGop is unchanged.
enum class PictureStrategy : hetero::Id { legacy_r4=7100, staged_v1=8100 };
enum class PictureStage : unsigned { analysis,open_loop,shortlist,reconstruct,filter,publish,count };
enum class PictureObject : unsigned { original=1,analysis,search,shortlist,recon,decision,filtered,manifest };
constexpr hetero::Id operation(PictureStage s){return 8101+unsigned(s);}
constexpr hetero::Id equivalence(PictureStage s){return 8201+unsigned(s);}
struct PictureConfig {
    hetero::Id session{},generation{};
    PictureStrategy strategy=PictureStrategy::staged_v1;
    // Byte extents of disjoint, consecutive regions in a bounded plane.
    // Not a full AV1 block geometry/partition contract.
    std::vector<uint64_t> region_bytes;
    unsigned frames=2;
    unsigned candidates=4;
};
constexpr unsigned max_regions=8;
constexpr uint64_t candidate_record_bytes=16;
constexpr uint64_t decision_bytes=8;
// Each semantic stage consumes caller-supplied provider capability declarations.
// The adapter cannot register hardware, allocate or grant proof.
using PictureCapabilities=std::array<std::vector<hetero::Capability>,unsigned(PictureStage::count)>;
hetero::DataVersion picture_version(const PictureConfig&,unsigned frame,PictureObject,unsigned region=0);
hetero::SemanticWindow compile_picture_window(hetero::SemanticWindowCompiler&,const PictureConfig&,const PictureCapabilities&);
}

#pragma once
#include "gav1/key_encoder.hpp"
#include "hetero/host_profile.hpp"
#include <memory>
namespace gav1 {
struct ResidentNumericStats {
 uint64_t batches{},regions{},launches{},transfers{},proofs{},retired{},h2d{},d2h{},pool_uploads{},active_candidates{},eligible_candidates{},wall_ns{},device_peak{},pinned_peak{};
};
// Separate codec strategy; approximate search is never registered as
// equivalent to the exact reference operation. Both use normative inverse.
enum class ResidentNumericStrategy {reference, sm70_parallel_projection, intra_anchor_analysis};
class ResidentNumericSession {
 public:
 ResidentNumericSession(const char* cubin,const hetero::HostSnapshot&,const hetero::ResourceProfile&,ResidentNumericStrategy=ResidentNumericStrategy::reference);
 ~ResidentNumericSession();
 ResidentNumericSession(const ResidentNumericSession&)=delete;
 ResidentNumericSession& operator=(const ResidentNumericSession&)=delete;
 void bind(unsigned w,unsigned h,std::span<const CodecBinding>);
 std::vector<NativeNumeric> execute(std::span<const InverseRegion>,bool fault=false);
 std::vector<IntraAnchorAnalysis> execute_intra(std::span<const InverseRegion>,bool fault=false);
 // Quiescent exact intra -> inter transition; returns completed I stats.
 ResidentNumericStats begin_inter(unsigned w,unsigned h,std::span<const CodecBinding>);
 bool close() noexcept;
 bool failed()const noexcept;
 const ResidentNumericStats& stats()const noexcept;
 private:struct Impl;std::unique_ptr<Impl> impl_;
};
}

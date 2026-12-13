#pragma once
#include "gav1/key_encoder.hpp"
#include "gav1/fusion_tuning.hpp"
#include "hetero/host_profile.hpp"
#include "hetero/bounded_backing_pool.hpp"
#include "hetero/batch_rendezvous.hpp"
#include "hetero/event_batch_queue.hpp"
#include <memory>
namespace gav1 {
struct ResidentNumericStats {
 uint64_t batches{},regions{},launches{},transfers{},proofs{},retired{},h2d{},d2h{},pool_uploads{},active_candidates{},eligible_candidates{},wall_ns{},device_peak{},pinned_peak{},peak_stage_pending{},dual_upload_batches{},early_h2d{},early_uploads{};
};
// Separate codec strategy; approximate search is never registered as
// equivalent to the exact reference operation. Both use normative inverse.
enum class ResidentNumericStrategy {reference, sm70_parallel_projection, intra_anchor_analysis};
// Experimental shared CUDA context. Lane reservations are bounded across
// GOPs; each lane still owns its stream, event and backing slots.
struct ResidentAssetStats {uint64_t module_loads{},table_uploads{},table_bytes{},module_unloads{},table_frees{};};
class ResidentNumericContext {
 public:
 ResidentNumericContext(unsigned lanes,uint64_t host_budget,uint64_t device_budget,uint64_t pinned_budget,bool pooled=false,const char* asset_cubin=nullptr,bool async_stages=false,bool fused=false,bool event_fused=false,bool resident_input=false,FusionTuning tuning={},bool compact_return=false);
 ~ResidentNumericContext();
 ResidentNumericContext(const ResidentNumericContext&)=delete;
 ResidentNumericContext& operator=(const ResidentNumericContext&)=delete;
 unsigned peak_lanes()const noexcept;
 bool pooled()const noexcept;
 bool shared_assets()const noexcept;
 bool async_stages()const noexcept;
 bool fused()const noexcept;
 hetero::RendezvousStats fused_stats()const;
 bool event_fused()const noexcept;
 bool resident_input()const noexcept;
 hetero::EventBatchStats event_fused_stats()const;
 ResidentAssetStats asset_stats()const;
 hetero::BackingPoolStats pool_stats()const;
 bool failed()const noexcept;
 bool close()noexcept;
 private:
 friend class ResidentNumericSession;
 struct Impl;std::unique_ptr<Impl> impl_;
};
struct ResidentNumericLifecycle {
 uint64_t allocations{},reuses{},sealed_gops{};
};
class ResidentNumericSession {
 public:
 ResidentNumericSession(const char* cubin,const hetero::HostSnapshot&,const hetero::ResourceProfile&,ResidentNumericStrategy=ResidentNumericStrategy::reference,std::shared_ptr<ResidentNumericContext> shared={});
 ~ResidentNumericSession();
 ResidentNumericSession(const ResidentNumericSession&)=delete;
 ResidentNumericSession& operator=(const ResidentNumericSession&)=delete;
 void preload(unsigned w,unsigned h,std::span<const uint8_t> i,std::span<const uint8_t> p);
 void bind(unsigned w,unsigned h,std::span<const CodecBinding>);
 std::vector<NativeNumeric> execute(std::span<const InverseRegion>,bool fault=false);
 std::vector<IntraAnchorAnalysis> execute_intra(std::span<const InverseRegion>,bool fault=false);
 // Quiescent exact intra -> inter transition; returns completed I stats.
 void advance_compact_frame();
 ResidentNumericStats begin_inter(unsigned w,unsigned h,std::span<const CodecBinding>);
 // Retire the completed P phase and return to an unbound I phase.
 // Same owner and allocation backing; next batch must upload a new pool.
 ResidentNumericStats seal_inter_for_next_gop();
 ResidentNumericLifecycle lifecycle()const noexcept;
 bool close() noexcept;
 bool failed()const noexcept;
 const ResidentNumericStats& stats()const noexcept;
 private:struct Impl;std::unique_ptr<Impl> impl_;
};
}

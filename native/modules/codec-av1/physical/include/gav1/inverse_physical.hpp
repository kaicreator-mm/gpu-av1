#pragma once
#include "gav1/key_encoder.hpp"
#include "hetero/host_profile.hpp"
#include <memory>
namespace gav1 {
struct InverseRouteStats {
    uint64_t batches{},blocks{},gpu_launches{},proofs{},transfers{},h2d{},d2h{},commits{},retired{},compared{},failed_wire{};
    uint64_t structurally_checked{},oracle_ns{},resident_projections{},host_publications{},fused_projections{},max_batch_blocks{};
    uint64_t shared_prediction_hits{},shared_prediction_bytes_saved{},packed_input_bytes{},pack_ns{},planning_ns{},host_expand_ns{},host_result_bytes{},host_result_peak_bytes{};
    uint64_t reference_uploads{},reference_bytes{},reference_reads{},reference_bind_ns{};
    uint64_t peak_device_bytes{},peak_pinned_bytes{},scratch_per_block{},wall_ns{};
    uint64_t cpu_batches{},cpu_proofs{},cpu_commits{},cpu_retired{};
    uint64_t backing_allocations{},backing_frees{},backing_reuses{},backing_leases{},backing_retirements{},backing_reserved_device{},backing_reserved_pinned{},backing_peak_device{},backing_peak_pinned{},backing_live_device{},backing_live_pinned{};
    bool backing_quarantined{};
};
// Explicit per-session research setting. Full independent comparison is
// the default. The experimental route requires an external exact GOP
// comparison; it is NOT a qualified production capability or fallback.
enum class InverseAudit {full, paired_experiment};
enum class InversePlacement {gpu_first, cpu_first};
enum class InverseWire {legacy, compact, resident_projection, sm70_fused_projection, sm70_shared_projection, sm70_reference_projection, sm70_coordinate_projection};
enum class InverseBacking {per_batch, persistent};
// Actual bounded mandatory inter inverse provider. Persistent driver
// owner; each sealed batch has a separate generated checked plan.
// Caller must hold idle V100 lease and have no other active ledger.
class InversePhysicalSession {
public:
    InversePhysicalSession(const char* cubin,const char* cpu_oracle,const hetero::HostSnapshot&,const hetero::ResourceProfile&,InverseAudit audit=InverseAudit::full, InversePlacement placement=InversePlacement::gpu_first, InverseWire wire=InverseWire::legacy, InverseBacking backing=InverseBacking::per_batch,unsigned max_blocks=inverse_batch_limit);
    ~InversePhysicalSession();
    InversePhysicalSession(const InversePhysicalSession&)=delete;
    InversePhysicalSession& operator=(const InversePhysicalSession&)=delete;
    void execute(std::span<const int>,std::span<int>,unsigned,bool fault=false);
    void bind_reference(unsigned width,unsigned height,std::span<const CodecBinding>);
    void execute_packed(std::span<const int>,std::span<int>,unsigned,bool fault=false);
    void execute_regions(std::span<const int>,std::span<int>,unsigned,std::span<const InverseRegion>,bool fault=false);
    bool close()noexcept;
    const InverseRouteStats& stats()const noexcept;
    bool failed()const noexcept;
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}

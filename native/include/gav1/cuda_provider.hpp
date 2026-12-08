#pragma once
#include "gav1/continuous.hpp"
#include "gav1/score.h"
#include <span>
namespace hetero {class CompletionSignal;}
namespace gav1 {
struct CudaFrontierStats {
    uint64_t batches{},completed{},candidates{},h2d{},d2h{},sentinel_bytes{};
    uint64_t frame_h2d{},summary_d2h{},selected_d2h{},selected_candidates{};
    size_t device_bytes{},pinned_bytes{},scratch_bound{},peak_reserved{};
    size_t frame_storage_bytes{},frame_pinned_bytes{};
    uint64_t prefetches{},prefetch_ns{},prefetch_score_overlap_ns{};
    bool poisoned{},closed{},context_destroyed{},quarantined{};
    unsigned cleanup_errors{};
    unsigned admitted_slots{},admitted_groups{};
};
struct ResidentGroup {
    uint32_t plane{},src_x{},src_y{},ref_x{},ref_y{},count{},qindex{};
    gav1_sparse_coeff coeff[2]{};
};
struct ResidentSummary {int32_t error{};uint32_t pixels{};uint64_t sse{};};
struct SelectionBatch {
    std::shared_ptr<ExternalEvent> event;
    std::shared_ptr<std::vector<gav1_score_result>> results;
};
class ResidentBatch:public ExternalEvent {
public:
    virtual std::span<const ResidentSummary> summaries() const=0;
    // Exactly one successful candidate per group (or UINT32_MAX to skip).
    // Returned event retains the slot until selected pixels complete.
    virtual SelectionBatch select(std::span<const uint32_t>)=0;
};
struct FrontierBatch {
    std::shared_ptr<ExternalEvent> event;
    std::shared_ptr<std::vector<gav1_score_result>> results;
    size_t input_bytes{},output_bytes{};
};
// Scoped SM70 exact sparse-frontier transport, single owner. Callers pin
// the cubin digest and obtain exclusive idle-device admission before create.
// Two reserved slots; submit to Continuous promptly; retry only after
// progress. Results are owned independently of slot reuse.
// Explicit adapter limits derived from caller admission. Device cap
// includes scratch; pinned cap is a subset of caller host authority.
// Legacy constructors preserve the old bounded two-slot profile.
struct CudaFrontierLimits {
    size_t device_bytes=128*1024*1024,pinned_bytes=2*1024*1024,
           scratch_bytes=128*1024*1024;
    unsigned max_slots=2,max_groups=32;
    bool prefetch=false;
};
class CudaFrontier {
public:
    explicit CudaFrontier(const char* cubin);
    CudaFrontier(const char* cubin,CudaFrontierLimits);
    CudaFrontier(const char* cubin,uint32_t width,uint32_t height,
                 std::span<const uint8_t> source,std::span<const uint8_t> reference);
    CudaFrontier(const char* cubin,uint32_t width,uint32_t height,
                 std::span<const uint8_t> source,std::span<const uint8_t> reference,CudaFrontierLimits);
    std::shared_ptr<ResidentBatch> reserve_resident(std::span<const ResidentGroup>,bool next_pair=false);
    // Quiescent epoch advance: previous source becomes reference.
    void advance_resident(std::span<const uint8_t> next_source);
    // Caller seals future old-pair readers; registry proves active readers drained.
    void rotate_after_readers(std::span<const uint8_t> next_source);
    void prefetch_resident(std::span<const uint8_t> next_source);
    void finish_prefetch();
    bool poll_prefetch();
    void enable_completion_signal(std::shared_ptr<hetero::CompletionSignal>);
    ~CudaFrontier();
    CudaFrontier(const CudaFrontier&)=delete;
    CudaFrontier& operator=(const CudaFrontier&)=delete;
    FrontierBatch reserve(std::span<const gav1_score_group>);
    CudaFrontierStats stats() const;
    // Explicit teardown proof required for successful qualification.
    void close();
    // Terminal fault/cancel: synchronize and destroy context, never recycle
    // uncertain DMA buffers. True certifies quiescence, not success.
    bool abort() noexcept;
private:
    struct State;std::shared_ptr<State> state_;
};
}

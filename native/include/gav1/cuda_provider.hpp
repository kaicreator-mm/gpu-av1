#pragma once
#include "gav1/continuous.hpp"
#include "gav1/score.h"
#include <span>
namespace gav1 {
struct CudaFrontierStats {
    uint64_t batches{},completed{},candidates{},h2d{},d2h{},sentinel_bytes{};
    size_t device_bytes{},pinned_bytes{},scratch_bound{},peak_reserved{};
    bool poisoned{},closed{},context_destroyed{},quarantined{};
    unsigned cleanup_errors{};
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
class CudaFrontier {
public:
    explicit CudaFrontier(const char* cubin);
    ~CudaFrontier();
    CudaFrontier(const CudaFrontier&)=delete;
    CudaFrontier& operator=(const CudaFrontier&)=delete;
    FrontierBatch reserve(std::span<const gav1_score_group>);
    CudaFrontierStats stats() const;
    // Explicit teardown proof required for successful qualification.
    void close();
private:
    struct State;std::shared_ptr<State> state_;
};
}

#pragma once
#include "hetero/contracts.hpp"
#include <functional>
namespace hetero {
struct TransformPoolStats {uint64_t slots{},bytes_per_slot{},device_bytes{},pinned_bytes{},h2d{},d2h{},generations{},recycles{},peak_live{},kernel_ns{},upload_ns{},download_ns{};bool destroyed{};};
class CudaTransformPool {
public:
    // Explicit external admission; allocate whole pool once, retain
    // generation-specific lease until actual D2H completion.
    CudaTransformPool(const ResourceProfile&,size_t elements,size_t max_slots);
    ~CudaTransformPool();
    CudaTransformPool(const CudaTransformPool&)=delete;
    bool available()const;
    std::unique_ptr<CompletionEvent> produce(const Operation&,DataVersion,std::span<const uint32_t>);
    std::unique_ptr<CompletionEvent> consume(const Operation&,DataVersion,std::span<uint32_t>);
    TransformPoolStats stats()const;
    void close();
    bool abort()noexcept;
private:
    struct Impl;std::unique_ptr<Impl> impl_;
};
}

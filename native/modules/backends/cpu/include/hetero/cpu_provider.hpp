#pragma once
#include "hetero/contracts.hpp"
#include "hetero/completion_signal.hpp"
#include <functional>
namespace hetero {
// The caller owns the admitted CPU set and backing data leases. Handlers
// run concurrently and may touch only the registered immutable inputs
// and task-owned outputs. No scheduler/codec callbacks on worker threads.
using CpuHandler=std::function<void(int,std::span<const DataAccess>,std::span<const std::byte>)>;
struct CpuImplementation {Id id;CpuHandler execute;};
struct CpuLimits {size_t slots{},payload_bytes{},accesses{};};
struct CpuStats {uint64_t submitted{},completed{},failed{};size_t workers{},peak_active{};};
class CpuProvider final:public Provider {
public:
    CpuProvider(const ResourceProfile&,CpuLimits,std::vector<CpuImplementation>,std::shared_ptr<CompletionSignal> signal={});
    ~CpuProvider() override;
    CpuProvider(const CpuProvider&)=delete;
    CpuProvider& operator=(const CpuProvider&)=delete;
    // Owner-thread capacity query. submit consumes copies before returning;
    // insufficient capacity is rejected before binding an operation event.
    bool available()const;
    std::unique_ptr<CompletionEvent> submit(const Submission&)override;
    CpuStats stats()const;
    uint64_t completion_epoch()const;
    void wait_completion(uint64_t after);
private:
    struct Impl;std::unique_ptr<Impl> impl_;
};
}

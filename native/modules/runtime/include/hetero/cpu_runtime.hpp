#pragma once
#include "hetero/cpu_provider.hpp"
#include <deque>
#include <thread>
namespace hetero {
// Initial owner-driven CPU path. CPU lanes belong to the persistent
// worker pool, not queued jobs. Descriptor storage is separately reserved;
// job charges cover codec-owned work/result storage and logical slots.
// Callbacks are owner-only, non-reentrant. Backing data lives until commit
// or cancel has quiesced every submitted event.
struct CpuRequest {
    Id task,implementation;
    Credits charge;
    std::span<const DataAccess> accesses;
    std::span<const std::byte> payload;
    std::function<void()> commit;
};
struct CpuRuntimeStats {uint64_t admitted{},committed{},pressure{};size_t peak_live{};};
class CpuRuntime {
public:
    CpuRuntime(const ResourceProfile&,CpuLimits,uint64_t provider_host_reservation,std::vector<CpuImplementation>);
    ~CpuRuntime();
    CpuRuntime(const CpuRuntime&)=delete;
    CpuRuntime& operator=(const CpuRuntime&)=delete;
    bool submit(const CpuRequest&);
    bool progress(bool wait);
    void drain();
    void cancel();
    bool poisoned()const noexcept{return poisoned_;}
    size_t live()const noexcept{return pending_.size();}
    const Credits& charged()const noexcept{return ledger_.used();}
    CpuRuntimeStats stats()const noexcept{return stats_;}
    CpuStats provider_stats()const{return provider_.stats();}
private:
    struct Pending {Operation op;Ticket ticket;std::unique_ptr<CompletionEvent> event;std::function<void()> commit;};
    static Credits job_budget(const ResourceProfile&,CpuLimits,uint64_t);
    const std::thread::id owner_=std::this_thread::get_id();
    CreditLedger ledger_;CpuProvider provider_;std::deque<Pending> pending_;
    CpuRuntimeStats stats_;bool poisoned_{},committing_{};
    void owner_only()const;
};
}

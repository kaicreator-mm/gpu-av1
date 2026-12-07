#pragma once
#include "hetero/cpu_provider.hpp"
#include <deque>
#include <list>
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
// One retained output, one dependent release operation. The selector and
// final consumer are owner callbacks. Independent retained chains may
// complete out of order; codec ordered commit is a separate domain.
struct CpuRetainedRequest {
    Id task,implementation,release_task,release_implementation;
    DataVersion output;
    Credits work,retained,release;
    std::span<const DataAccess> producer_accesses;
    std::span<const std::byte> producer_payload;
    std::span<const DataAccess> release_accesses;
    std::function<std::vector<std::byte>()> select;
    std::function<void()> commit;
    std::shared_ptr<void> backing;
};
struct CpuRuntimeStats {uint64_t admitted{},committed{},pressure{},retained_admitted{},retained_published{},retained_released{};size_t peak_live{};};
class CpuRuntime {
public:
    CpuRuntime(const ResourceProfile&,CpuLimits,uint64_t provider_host_reservation,std::vector<CpuImplementation>);
    ~CpuRuntime();
    CpuRuntime(const CpuRuntime&)=delete;
    CpuRuntime& operator=(const CpuRuntime&)=delete;
    bool submit(const CpuRequest&);
    bool submit_retained(const CpuRetainedRequest&);
    bool progress(bool wait);
    void drain();
    void cancel();
    bool poisoned()const noexcept{return poisoned_;}
    size_t live()const noexcept{return poisoned_?0:pending_.size()+retained_.size();}
    const Credits& charged()const noexcept{return ledger_.used();}
    CpuRuntimeStats stats()const noexcept{return stats_;}
    CpuStats provider_stats()const{return provider_.stats();}
private:
    struct Pending {Operation op;Ticket ticket;std::unique_ptr<CompletionEvent> event;std::function<void()> commit;};
    struct Retained {
        std::unique_ptr<VersionLifetime> version;
        Operation producer,consumer;
        std::optional<Ticket> ticket;
        std::unique_ptr<CompletionEvent> event;
        Id implementation;
        std::vector<DataAccess> release_accesses;
        std::function<std::vector<std::byte>()> select;
        std::function<void()> commit;
        std::shared_ptr<void> backing;
        bool releasing{};
    };
    static Credits job_budget(const ResourceProfile&,CpuLimits,uint64_t);
    const std::thread::id owner_=std::this_thread::get_id();
    // Retained records (including quarantined backing) outlive ledger
    // destruction. Provider is joined before backing memory is destroyed.
    std::list<Retained> retained_;
    CreditLedger ledger_;CpuProvider provider_;std::deque<Pending> pending_;
    CpuLimits limits_;
    CpuRuntimeStats stats_;bool poisoned_{},committing_{};
    void owner_only()const;
    bool progress_ready();
    void quarantine_all();
};
}

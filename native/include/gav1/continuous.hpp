#pragma once
#include <cstdint>
#include <cstddef>
#include <functional>
#include <memory>
#include <vector>
namespace gav1 {
// Single codec owner. Persistent workers compute; only owner commits.
// All callbacks must express waits via dependencies, not wait for
// work the scheduler has not submitted. External callbacks are owner-only.
// Dependencies must refer to earlier admitted tickets. Retired tickets
// denote committed work. No whole-window barrier; drain only at end.
enum class ReadyAfter : uint8_t {computed,committed};
struct Edge {uint64_t ticket;ReadyAfter after;};
// A provider operation is submitted and polled on the single codec owner.
// start() must not block on device completion. ready() certifies that all
// writes/results are visible; false means outstanding. retire() must ensure
// no further access to job-owned data, even after partial submit failure.
// Providers must quarantine unsafe device allocations internally on failure.
struct ExternalEvent {
    virtual ~ExternalEvent()=default;
    virtual void start()=0;
    virtual bool ready()=0;
    virtual void retire() noexcept=0;
};
struct Job {
    std::vector<Edge> deps;
    size_t bytes;
    std::function<void()> compute,commit;
    std::shared_ptr<ExternalEvent> external{};
    // Optional external completion publication: owner-only, after actual
    // event retirement and before computed dependencies become ready.
    // Not a codec context/ordered commit hook.
    std::function<void()> on_completed{};
};
struct ContinuousStats {uint64_t admitted{},computed{},committed{},backpressure{};size_t peak_live{},peak_running{},peak_bytes{};uint64_t external_started{},external_completed{},external_polls{};size_t peak_external{};};
class Continuous {
public:
    Continuous(size_t workers,size_t slots,size_t byte_cap);
    ~Continuous();
    Continuous(const Continuous&)=delete;
    Continuous& operator=(const Continuous&)=delete;
    // On capacity pressure returns false without admitting/moving job.
    bool submit(Job&&,uint64_t& ticket);
    // Service external providers independently of ordered commit;
    // commit next ready ticket, wait only if requested and live work.
    bool progress(bool wait);
    void drain();
    // Poison and join all currently running callbacks; no further commits.
    void cancel();
    ContinuousStats stats() const;
    bool poisoned() const;
private:
    struct Impl;std::unique_ptr<Impl> p;
};
}

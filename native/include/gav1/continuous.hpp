#pragma once
#include <cstdint>
#include <cstddef>
#include <functional>
#include <memory>
#include <vector>
namespace gav1 {
// Single codec owner. Persistent workers compute; only owner commits.
// Dependencies must refer to earlier admitted tickets. Retired tickets
// denote committed work. No whole-window barrier; drain only at end.
enum class ReadyAfter : uint8_t {computed,committed};
struct Edge {uint64_t ticket;ReadyAfter after;};
struct Job {
    std::vector<Edge> deps;
    size_t bytes;
    std::function<void()> compute,commit;
};
struct ContinuousStats {uint64_t admitted{},computed{},committed{},backpressure{};size_t peak_live{},peak_running{},peak_bytes{};};
class Continuous {
public:
    Continuous(size_t workers,size_t slots,size_t byte_cap);
    ~Continuous();
    Continuous(const Continuous&)=delete;
    Continuous& operator=(const Continuous&)=delete;
    // On capacity pressure returns false without admitting/moving job.
    bool submit(Job&&,uint64_t& ticket);
    // Commit next ready ticket; wait only if requested and live work.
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

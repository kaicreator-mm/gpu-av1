#pragma once
#include <array>
#include <cstdint>
#include <stdexcept>
#include <limits>
namespace r7 {
// One owner thread, per-session event ownership; no scheduler or CUDA calls.
// Only the provider may signal completed events after actual event query/wait.
class TransferSlots {
public:
    enum class Phase {free, upload, compute, download, drain};
    struct Token {std::size_t slot;std::uint64_t generation;};
    explicit TransferSlots(std::size_t credits):cap_(credits) {
        if(!credits||credits>slots_.size())throw std::invalid_argument("credits");
    }
    Token acquire(std::uint64_t reference) {
        if(aborted_)throw std::logic_error("aborted");
        for(std::size_t i=0;i<cap_;++i){
            auto& s=slots_[i];if(s.phase!=Phase::free)continue;
            if(s.generation==std::numeric_limits<std::uint64_t>::max())throw std::overflow_error("generation");
            ++s.generation;s.reference=reference;s.phase=Phase::upload;return {i,s.generation};
        }
        throw std::logic_error("backpressure");
    }
    void uploaded(Token t,std::uint64_t reference){advance(t,reference,Phase::upload,Phase::compute);}
    void computed(Token t,std::uint64_t reference){advance(t,reference,Phase::compute,Phase::download);}
    void downloaded_and_consumed(Token t,std::uint64_t reference){advance(t,reference,Phase::download,Phase::free);}
    void abort() noexcept{
        aborted_=true;for(auto& s:slots_)if(s.phase!=Phase::free)s.phase=Phase::drain;
    }
    // Call only after the provider proves all own outstanding events/readers
    // drained. An abort itself is never permission to reuse a buffer.
    void drained(Token t,std::uint64_t reference){
        auto& s=get(t,reference);if(s.phase!=Phase::drain)throw std::logic_error("not draining");s.phase=Phase::free;
    }
    bool empty()const noexcept{for(auto& s:slots_)if(s.phase!=Phase::free)return false;return true;}
private:
    struct Slot{Phase phase=Phase::free;std::uint64_t generation=0,reference=0;};
    std::array<Slot,8> slots_{};std::size_t cap_;bool aborted_=false;
    Slot& get(Token t,std::uint64_t reference){
        if(t.slot>=cap_)throw std::logic_error("slot");
        auto& s=slots_[t.slot];
        if(s.phase==Phase::free||s.generation!=t.generation||s.reference!=reference)throw std::logic_error("stale token/reference");
        return s;
    }
    void advance(Token t,std::uint64_t reference,Phase from,Phase to){
        auto& s=get(t,reference);if(aborted_||s.phase!=from)throw std::logic_error("event order");s.phase=to;
    }
};
}

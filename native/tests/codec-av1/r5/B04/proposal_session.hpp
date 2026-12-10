#pragma once
#include <thread>
namespace gav1::r5::tx::test {
// This is only a bridge boundary guard; the neutral ledger owns credits.
class ProposalSession {
    const std::thread::id owner_=std::this_thread::get_id();
    enum class State { idle, active, failed, closed };
    State state_=State::idle;
public:
    bool owner() const noexcept { return owner_==std::this_thread::get_id(); }
    bool begin() noexcept {
        if(!owner()||state_!=State::idle)return false;
        state_=State::active;return true;
    }
    bool finish(bool success) noexcept {
        if(!owner()||state_!=State::active)return false;
        state_=success?State::idle:State::failed;return true;
    }
    bool can_close() const noexcept {
        return owner()&&(state_==State::idle||state_==State::failed);
    }
    bool close() noexcept {
        if(!can_close())return false;
        state_=State::closed;return true;
    }
};
}

#pragma once
#include <array>
#include <atomic>
#include <cerrno>
#include <cstdint>
#include <stdexcept>
#include <poll.h>
#include <sys/eventfd.h>
#include <unistd.h>
namespace hetero {
// Bounded, coalescing, level-triggered wake hint. Never an operation proof.
// One owner waits; workers and driver host functions only notify.
enum class CompletionKind:uint8_t {cpu,score,gather,dma};
class CompletionSignal {
    int fd_;
    std::array<std::atomic<uint64_t>,4> counts_{};
    std::atomic<uint64_t> errors_{};
public:
    CompletionSignal():fd_(eventfd(0,EFD_NONBLOCK|EFD_CLOEXEC)){
        if(fd_<0)throw std::runtime_error("completion eventfd");
    }
    ~CompletionSignal(){close(fd_);}
    CompletionSignal(const CompletionSignal&)=delete;
    CompletionSignal& operator=(const CompletionSignal&)=delete;
    void notify(CompletionKind k)noexcept{
        auto i=size_t(k);if(i>=counts_.size()){++errors_;return;}
        counts_[i].fetch_add(1,std::memory_order_relaxed);
        uint64_t one=1;ssize_t n;
        do{n=write(fd_,&one,sizeof one);}while(n<0&&errno==EINTR);
        if(n!=sizeof one&&!(n<0&&errno==EAGAIN))++errors_;
    }
    uint64_t count(CompletionKind k)const noexcept{return counts_[size_t(k)].load(std::memory_order_relaxed);}
    uint64_t errors()const noexcept{return errors_.load(std::memory_order_relaxed);}
    // Drain only when returning to the owner's proof poll. A notification
    // arriving between the proof poll and this wait is never lost.
    bool wait(uint64_t timeout_ns){
        if(!timeout_ns||timeout_ns>1000000)throw std::logic_error("completion wait bound");
        pollfd p{fd_,POLLIN,0};timespec timeout{0,long(timeout_ns)};
        int rc=ppoll(&p,1,&timeout,nullptr);
        if(rc<0&&errno==EINTR)return false;
        if(rc<0||(p.revents&(POLLERR|POLLHUP|POLLNVAL)))throw std::runtime_error("completion wait");
        if(!rc)return false;
        uint64_t n{};ssize_t got;
        do{got=read(fd_,&n,sizeof n);}while(got<0&&errno==EINTR);
        if(got<0&&errno==EAGAIN)return false;
        if(got!=sizeof n)throw std::runtime_error("completion drain");
        return true;
    }
};
}

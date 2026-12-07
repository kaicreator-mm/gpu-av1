#pragma once
#include "hetero/contracts.hpp"
#include <mutex>
namespace hetero {
// Fixed, aligned, physically allocated host blocks. Caller deducts
// reserved_bytes() from the common host envelope before runtime admission.
// Pinned memory requires a separate authorized provider; this pool never
// silently claims page-locked storage. Shared lease retains the pool state.
class HostPool {
    struct State;
public:
    class Lease {
    public:
        ~Lease();
        Lease(const Lease&)=delete;
        Lease& operator=(const Lease&)=delete;
        std::span<std::byte> bytes()const noexcept;
    private:
        friend class HostPool;
        Lease(std::shared_ptr<State>,size_t);
        std::shared_ptr<State> state_;size_t index_;
    };
    HostPool(const ResourceProfile&,size_t blocks,size_t block_bytes);
    std::shared_ptr<Lease> acquire();
    size_t reserved_bytes()const noexcept;
    size_t live()const;
private:
    std::shared_ptr<State> state_;
};
}

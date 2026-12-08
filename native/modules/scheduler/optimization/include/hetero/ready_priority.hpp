#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>
namespace hetero {
// Only orders the owner's existing ready set. Never creates readiness,
// reserves credit, moves replicas, wakes workers or submits work.
enum class ReadyOrderStatus : uint8_t { valid, invalid, bounds };
struct ReadyOrder {
    ReadyOrderStatus status=ReadyOrderStatus::invalid;
    std::vector<size_t> steps;
    size_t examined{};
};
// Stable descending remaining-path cost within a bounded ready prefix.
// The unchanged suffix remains available; no dependency or admission
// decision is inferred. A zero prefix is the exact identity comparator.
inline ReadyOrder order_ready_prefix(std::span<const size_t> ready,
    std::span<const uint64_t> remaining_ns,size_t prefix) {
    ReadyOrder out;
    if(ready.size()>1024||remaining_ns.size()>4096||prefix>1024){
        out.status=ReadyOrderStatus::bounds;return out;
    }
    std::vector<bool> seen(remaining_ns.size());
    for(auto s:ready){
        if(s>=remaining_ns.size()||seen[s]||!remaining_ns[s])return out;
        seen[s]=true;
    }
    out.steps.assign(ready.begin(),ready.end());
    out.examined=std::min(prefix,ready.size());
    std::stable_sort(out.steps.begin(),out.steps.begin()+out.examined,
        [&](auto a,auto b){return remaining_ns[a]>remaining_ns[b];});
    out.status=ReadyOrderStatus::valid;
    return out;
}
}

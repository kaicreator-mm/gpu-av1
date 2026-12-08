#pragma once
#include <cstdint>
#include <span>
#include <stdexcept>
#include <set>
#include <tuple>
#include <optional>
namespace hetero {
// Finite candidate set supplied by physical admission authority.
// Calibration is frozen before held-out execution; no extrapolation.
struct LayoutChoice {
    unsigned slots,groups;
    uint64_t cost_ns;
};
inline LayoutChoice choose_calibrated_layout(std::span<const LayoutChoice> measured,
                                             std::span<const std::pair<unsigned,unsigned>> admitted){
    if(measured.empty()||admitted.empty()||measured.size()>64||admitted.size()>64)
        throw std::logic_error("layout catalog bound");
    std::set<std::pair<unsigned,unsigned>> allowed,seen;
    for(auto x:admitted)
        if(!x.first||x.first>8||!x.second||x.second>32||!allowed.insert(x).second)
            throw std::logic_error("layout admission identity");
    std::optional<LayoutChoice> best;
    for(auto x:measured){
        auto key=std::pair{x.slots,x.groups};
        if(!x.cost_ns||!allowed.contains(key)||!seen.insert(key).second)
            throw std::logic_error("layout calibration identity");
        if(!best||std::tuple{x.cost_ns,x.slots,x.groups}<std::tuple{best->cost_ns,best->slots,best->groups})best=x;
    }
    if(seen!=allowed)throw std::logic_error("incomplete layout calibration");
    return *best;
}
}

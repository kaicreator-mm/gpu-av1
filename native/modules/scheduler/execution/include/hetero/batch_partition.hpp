#pragma once
#include <cstdint>
#include <cstddef>
#include <span>
#include <vector>
#include <stdexcept>
#include <map>
#include <tuple>
namespace hetero {
// Input must already be independently executable within a dependency
// phase. Never merge across phase, route, shape or data-version domain.
// Caller maps every constituent dependency and result; grouping alone
// confers no execution authority. Limits are per task and per partition.
struct BatchAtom{uint64_t phase,route,shape,domain;size_t units;bool merge;};
inline std::vector<std::vector<size_t>> partition_batches(std::span<const BatchAtom> atoms,size_t limit){
    if(!limit||atoms.empty()||atoms.size()>4096)throw std::logic_error("batch partition bound");
    using Key=std::tuple<uint64_t,uint64_t,uint64_t,uint64_t>;
    std::map<Key,size_t> open;
    std::vector<std::vector<size_t>> groups;
    std::vector<size_t> sizes;
    for(size_t i=0;i<atoms.size();++i){
        const auto& a=atoms[i];
        if(!a.units||a.units>limit)throw std::logic_error("batch atom size");
        Key key{a.phase,a.route,a.shape,a.domain};
        auto it=open.find(key);
        if(a.merge&&it!=open.end()&&a.units<=limit-sizes[it->second]){
            groups[it->second].push_back(i);sizes[it->second]+=a.units;
        }else{
            if(a.merge)open[key]=groups.size();
            groups.push_back({i});sizes.push_back(a.units);
        }
    }
    return groups;
}
}

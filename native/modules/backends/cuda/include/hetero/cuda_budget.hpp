#pragma once
#include <algorithm>
#include <cstdint>
#include <limits>
#include <optional>
namespace hetero {
// No CUDA driver or codec dependencies. All byte costs are supplied by
// the admitted adapter; the solver searches a finite slot/batch grid.
struct CudaBudget {uint64_t device{},pinned{},scratch{};unsigned slots{},groups{};};
struct CudaBatchCost {uint64_t input{},output{},aux{},scratch{};};
struct CudaLayout {unsigned slots{},groups{};uint64_t device{},pinned{},scratch{};CudaBatchCost per_slot{};};
template<class Cost>std::optional<CudaLayout> choose_cuda_layout(CudaBudget b,uint64_t persistent,Cost cost){
    if(!b.slots||b.slots>8||!b.groups||b.groups>32||!b.device||!b.pinned||!b.scratch||
       b.scratch>b.device||persistent>b.device)return {};
    std::optional<CudaLayout> best;
    auto add=[](uint64_t a,uint64_t c)->std::optional<uint64_t>{
        if(c>UINT64_MAX-a)return {};
        return a+c;
    };
    for(unsigned g=1;g<=b.groups;g++){
        auto c=cost(g);auto p=add(c.input,c.output);
        if(!p||!c.input||!c.output)continue;
        auto d=add(*p,c.aux);if(!d)continue;
        auto full=add(*d,c.scratch);if(!full||!*full)continue;
        for(unsigned s=1;s<=b.slots;s++){
            if(*p>b.pinned/s||c.scratch>b.scratch/s||*full>(b.device-persistent)/s)continue;
            CudaLayout a{s,g,persistent+s*(*d),s*(*p),s*c.scratch,c};
            if(!best||s*g>best->slots*best->groups||
               (s*g==best->slots*best->groups&&s>best->slots))best=a;
        }
    }
    return best;
}
}

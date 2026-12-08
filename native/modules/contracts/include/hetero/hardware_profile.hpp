#pragma once
#include "hetero/host_profile.hpp"
#include <algorithm>
#include <optional>
#include <span>

namespace hetero {
// Descriptors are borrowed, immutable for a planning frontier. Discovery
// describes support/capacity; ResourceProfile remains admission authority.
// Neither discovery nor a provider registration proves physical execution.
struct ComputeCapability {
    uint32_t major{}, minor{};
    auto operator<=>(const ComputeCapability&) const = default;
};
struct CudaDescription {
    std::optional<ComputeCapability> architecture;
    std::optional<uint32_t> multiprocessors, warp_size, max_block_threads, copy_engines;
    std::optional<uint64_t> shared_bytes_per_block, cache_bytes, global_bytes;
    std::optional<bool> streams, events, concurrent_kernels;
};
struct HardwareDevice {
    Id id{}, storage{};
    DeviceKind kind{};
    bool provider_registered{};
    std::optional<uint32_t> lanes;
    std::optional<CudaDescription> cuda;
};
struct HardwareStorage {
    Id id{};
    Location location{};
    std::optional<uint64_t> capacity_bytes, alignment_bytes;
};
struct HardwareLink {
    Id id{}, from{}, to{}, engine{};
    std::optional<uint64_t> transfer_granule, alignment_bytes;
};
struct HardwareProfileView {
    Id hardware_identity{};
    const HostSnapshot& discovered_host;
    const ResourceProfile& admission;
    std::span<const HardwareDevice> devices;
    std::span<const HardwareStorage> storage;
    std::span<const HardwareLink> links;
};
inline bool known_positive(std::optional<uint64_t> n) noexcept { return !n || *n>0; }
inline const HardwareDevice* find_device(const HardwareProfileView& p,Id id) noexcept {
    for(const auto& d:p.devices) if(d.id==id) return &d;
    return nullptr;
}
inline const HardwareStorage* find_storage(const HardwareProfileView& p,Id id) noexcept {
    for(const auto& s:p.storage) if(s.id==id) return &s;
    return nullptr;
}
inline bool valid_hardware_profile(const HardwareProfileView& p) noexcept {
    const auto& h=p.discovered_host;
    const auto& a=p.admission;
    if(!p.hardware_identity||!h.generation||a.snapshot!=h.generation||
       !a.admitted.valid()||p.devices.empty()||p.devices.size()>64||
       p.storage.empty()||p.storage.size()>128||p.links.size()>256||
       a.admitted[Resource::cpu_lanes]>a.cpu_ids.size()||
       (a.avx2&&!h.avx2)||(a.avx512f&&!h.avx512f)||
       (a.admitted[Resource::host_bytes]&&(!h.memory_available_known||
          a.admitted[Resource::host_bytes]>h.available_bytes))) return false;
    for(size_t i=0;i<a.cpu_ids.size();++i){
        const auto id=a.cpu_ids[i];
        if(std::find(a.cpu_ids.begin(),a.cpu_ids.begin()+i,id)!=a.cpu_ids.begin()+i||
           std::none_of(h.lanes.begin(),h.lanes.end(),[&](const auto& l){return l.logical==id;})) return false;
    }
    for(size_t i=0;i<p.storage.size();++i){
        const auto& s=p.storage[i];
        if(!s.id||!known_positive(s.capacity_bytes)||!known_positive(s.alignment_bytes)||
           (s.location!=Location::host&&s.location!=Location::pinned&&s.location!=Location::device))return false;
        for(size_t j=0;j<i;++j)if(p.storage[j].id==s.id)return false;
    }
    for(size_t i=0;i<p.devices.size();++i){
        const auto& d=p.devices[i];
        if(!d.id||(d.lanes&&!*d.lanes))return false;
        for(size_t j=0;j<i;++j)if(p.devices[j].id==d.id)return false;
        if(d.kind==DeviceKind::io){if(d.provider_registered||d.cuda||d.storage)return false;continue;}
        if(d.kind==DeviceKind::dma){if(d.cuda||d.storage)return false;continue;}
        if(d.kind!=DeviceKind::cpu&&d.kind!=DeviceKind::cuda)return false;
        auto s=find_storage(p,d.storage);
        if(!s||((d.kind==DeviceKind::cuda)!=(s->location==Location::device)))return false;
        if(d.kind==DeviceKind::cpu&&d.cuda)return false;
        if(d.cuda){
            const auto& c=*d.cuda;
            if((c.architecture&&!c.architecture->major)||(c.multiprocessors&&!*c.multiprocessors)||
               (c.warp_size&&!*c.warp_size)||(c.max_block_threads&&!*c.max_block_threads)||
               !known_positive(c.shared_bytes_per_block)||!known_positive(c.cache_bytes)||
               !known_positive(c.global_bytes))return false;
        }
    }
    for(size_t i=0;i<p.links.size();++i){
        const auto& l=p.links[i];auto e=find_device(p,l.engine);
        if(!l.id||l.from==l.to||!find_storage(p,l.from)||!find_storage(p,l.to)||
           !e||e->kind!=DeviceKind::dma||!known_positive(l.transfer_granule)||
           !known_positive(l.alignment_bytes))return false;
        for(size_t j=0;j<i;++j)if(p.links[j].id==l.id)return false;
    }
    return true;
}
enum class CpuIsa:uint8_t {scalar,avx2,avx512f};
struct VariantRequirements {
    CpuIsa cpu_isa=CpuIsa::scalar;
    std::optional<ComputeCapability> minimum_cuda;
    bool needs_streams{}, needs_events{};
};
// Once at planning boundary, not per submission. Existing eligible() checks
// numeric task/capability/credit compatibility. Actual ledger still admits.
inline bool profile_eligible(const HardwareProfileView& p,const SemanticTask& t,
                             const Capability& c,const VariantRequirements& r={}) noexcept {
    if(!valid_hardware_profile(p)||!eligible(t,c,p.admission.admitted))return false;
    auto d=find_device(p,c.device);
    if(!d||!d->provider_registered||d->kind!=c.kind||
       !c.resources[Resource::task_slots]||!c.resources[Resource::event_slots])return false;
    if(c.kind==DeviceKind::cpu){
        if(r.minimum_cuda||r.needs_streams||r.needs_events||!c.resources[Resource::cpu_lanes]||
           (d->lanes&&c.resources[Resource::cpu_lanes]>*d->lanes))return false;
        switch(r.cpu_isa){
        case CpuIsa::scalar:return true;
        case CpuIsa::avx2:return p.admission.avx2;
        case CpuIsa::avx512f:return p.admission.avx512f;
        }
        return false;
    }
    if(c.kind!=DeviceKind::cuda||!p.admission.gpu_admitted||r.cpu_isa!=CpuIsa::scalar)return false;
    if(r.minimum_cuda&&(!d->cuda||!d->cuda->architecture||*d->cuda->architecture<*r.minimum_cuda))return false;
    if(r.needs_streams&&(!d->cuda||d->cuda->streams!=true))return false;
    if(r.needs_events&&(!d->cuda||d->cuda->events!=true))return false;
    return true;
}
inline bool profile_transfer_eligible(const HardwareProfileView& p,Id link,uint64_t bytes) noexcept {
    if(!bytes||!valid_hardware_profile(p))return false;
    for(const auto& l:p.links)if(l.id==link){
        auto e=find_device(p,l.engine);auto from=find_storage(p,l.from);auto to=find_storage(p,l.to);
        if(!e->provider_registered||((from->location==Location::device||to->location==Location::device)&&
            !p.admission.gpu_admitted))return false;
        if((from->capacity_bytes&&bytes>*from->capacity_bytes)||(to->capacity_bytes&&bytes>*to->capacity_bytes))return false;
        return !l.transfer_granule||bytes%*l.transfer_granule==0;
    }
    return false;
}

// Identity keys refer to registered exact scope/provenance. No implicit
// wildcard. Known zero is only for not-applicable/inactive quantitative
// dimensions. Nullopt is unknown and cannot match measured evidence.
enum class CostSubject:uint8_t {compute,transfer,control,contention};
struct CostEvidenceKey {
    CostSubject subject{};
    Id hardware{}, toolchain{}, driver{}, provider{}, implementation{}, equivalence{}, operation{}, device{};
    Id shape{}, precision{}, layout{}, residency{}, pressure{}, protocol{};
    std::optional<uint64_t> work_units, batch, workers, slots, link, bytes;
    bool operator==(const CostEvidenceKey&)const=default;
    bool complete()const noexcept {
        if(!hardware||!toolchain||!driver||!provider||!implementation||!equivalence||
           !operation||!device||!shape||!precision||!layout||!residency||!pressure||!protocol||
           !work_units||!*work_units||!batch||!workers||!slots||!link||!bytes)return false;
        if(subject==CostSubject::transfer)return *link&&*bytes;
        if(subject==CostSubject::compute)return *batch&&!*link&&!*bytes;
        return subject==CostSubject::control||subject==CostSubject::contention;
    }
};
struct MeasuredCostEvidence {
    CostEvidenceKey scope;
    Id receipt{}, window{};
    uint64_t duration_ns{}, samples{};
    std::optional<uint64_t> uncertainty_ns; // unknown remains unknown
};
enum class EvidenceMatch:uint8_t {unavailable,incompatible,exact_scope};
// Scope matching is not a claim of currentness, quality or authority.
// O03 must separately resolve receipt provenance, validity and uncertainty.
inline EvidenceMatch match_measured_evidence(const CostEvidenceKey& requested,
                                             const MeasuredCostEvidence& observed) noexcept {
    if(!requested.complete()||!observed.scope.complete()||!observed.receipt||
       !observed.window||!observed.duration_ns||!observed.samples)return EvidenceMatch::unavailable;
    return requested==observed.scope?EvidenceMatch::exact_scope:EvidenceMatch::incompatible;
}
}

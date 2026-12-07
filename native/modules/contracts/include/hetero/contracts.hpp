#pragma once
#include <array>
#include <compare>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <span>
#include <vector>

namespace hetero {
inline constexpr uint32_t contract_version=1;
// Task IDs are unique within the owning live runtime/ledger generation;
// never reuse a completion identity or mix proofs from another registry.
using Id=uint64_t;
struct DataVersion {
    Id session{}, object{}, version{};
    auto operator<=>(const DataVersion&) const=default;
};
enum class Location:uint8_t {host,pinned,device};
enum class DeviceKind:uint8_t {cpu,cuda,dma,io};
enum class DependencyKind:uint8_t {computed,published,committed};
// Host total includes pinned; device total includes scratch.
// Separate subset counters enforce ceilings without charging bytes twice.
enum class Resource:size_t {cpu_lanes,host_bytes,pinned_bytes,device_bytes,scratch_bytes,task_slots,event_slots,count};
struct Credits {
    std::array<uint64_t,static_cast<size_t>(Resource::count)> v{};
    uint64_t& operator[](Resource k){return v[static_cast<size_t>(k)];}
    uint64_t operator[](Resource k)const{return v[static_cast<size_t>(k)];}
    bool operator==(const Credits&) const=default;
    bool valid()const noexcept;
};
struct ResourceProfile {
    Id snapshot{};
    Credits admitted{};
    uint32_t logical_cpus{};
    uint32_t physical_cores{}; // zero = unknown
    std::vector<int> cpu_ids; // physical-first affinity selection
    uint64_t host_available{};
    bool avx2{},avx512f{};
    bool gpu_admitted{}; // discovery alone cannot set true
};
struct Dependency {Id task{};DependencyKind kind{};};
struct DataAccess {DataVersion data{};uint64_t offset{},bytes{};bool write{};};
// Borrowed immutable descriptors; the graph producer owns their storage.
struct SemanticTask {
    Id task{},operation{},commit_domain{},sequence{};
    std::span<const Dependency> dependencies;
    std::span<const DataAccess> accesses;
    uint64_t work_items{};
};
struct Capability {
    Id operation{},implementation{},equivalence{},device{};
    DeviceKind kind{};
    uint64_t min_items{},max_items{};
    bool split{},batch{},fuse{};
    Credits resources{};
};
// Structural eligibility only; cost and placement belong to S02.
bool valid_task(const SemanticTask&) noexcept;
bool eligible(const SemanticTask&,const Capability&,const Credits&) noexcept;
enum class EventStatus:uint8_t {pending,complete,failed};
class CompletionEvent;
class CompletionProof {
public:
    Id task()const noexcept{return task_;}
private:
    friend class CompletionEvent;
    explicit CompletionProof(Id task):task_(task){}
    Id task_;
};
// Provider owns the physical completion proof; runtime must not infer it
// from submission or ordered codec commit. No AV1 payload in this API.
class CompletionEvent {
public:
    explicit CompletionEvent(Id task);
    virtual ~CompletionEvent()=default;
    CompletionEvent(const CompletionEvent&)=delete;
    CompletionEvent& operator=(const CompletionEvent&)=delete;
    // Provider complete certifies all accesses done. No proof for a
    // pending or failed event; no arbitrary integer completion token.
    std::optional<CompletionProof> proof();
    Id task()const noexcept{return task_;}
    virtual EventStatus poll()=0;
    virtual bool quiesce() noexcept=0;
private:
    Id task_;
};
// submit consumes/copies descriptors before return; backing data leases
// stay live until certified completion or safe quiescence.
struct Submission {Id implementation{},task{};std::span<const DataAccess> accesses;std::span<const std::byte> payload;};
class Provider {
public:
    virtual ~Provider()=default;
    virtual std::unique_ptr<CompletionEvent> submit(const Submission&)=0;
};
// Owner-thread only. Each version object is immutable identity; copying is
// forbidden to avoid duplicating lifetime authority. Reader tokens unique
// for this version; expansion sealing prevents any further acquisition.
class VersionLifetime {
public:
    explicit VersionLifetime(DataVersion id,Id producer);
    VersionLifetime(const VersionLifetime&)=delete;
    VersionLifetime& operator=(const VersionLifetime&)=delete;
    DataVersion id()const noexcept{return id_;}
    void publish(const CompletionProof&);
    void acquire(Id consumer);
    void release(Id consumer,const CompletionProof&);
    void seal();
    void commit();
    bool can_retire()const noexcept;
    bool available()const noexcept{return published_&&!retired_&&!quarantined_;}
    void retire();
    void quarantine()noexcept{quarantined_=true;}
private:
    DataVersion id_;
    Id producer_;
    friend class CreditLedger;
    bool published_{},sealed_{},committed_{},retired_{},quarantined_{};
    std::map<Id,bool> readers_;
};
// Owner-thread atomic admission over all dimensions. A retained producer
// precharges the larger of producer footprint and retained + release
// footprint per dimension, since release depends on producer completion.
// Ordinary admission cannot borrow
// those credits. Infeasible admission returns no handle, with no mutation.
// Completion/retirement require actual event proof from the provider.
class CreditLedger {
public:
    explicit CreditLedger(Credits caps);
    CreditLedger(const CreditLedger&)=delete;
    CreditLedger& operator=(const CreditLedger&)=delete;
    std::optional<Id> admit(Credits work,Id producer);
    // output must outlive its ticket (runtime owns the version registry).
    std::optional<Id> admit_retained(Credits work,Credits retained,Credits release,VersionLifetime& output);
    void complete(Id ticket,const CompletionProof&);
    void begin_release(Id ticket,const VersionLifetime& version,Id release_task);
    void finish_release(Id ticket,const CompletionProof&,VersionLifetime& version);
    void quarantine(Id ticket);
    const Credits& used()const noexcept{return used_;}
    size_t live()const noexcept{return entries_.size();}
private:
    enum class State:uint8_t {running,retained,releasing,quarantined};
    struct Entry {Credits charged{},post_completion{};std::optional<DataVersion> output;VersionLifetime* owner{};Id producer{},release_task{};State state{};};
    Credits caps_,used_{};
    Id next_=1;
    std::map<Id,Entry> entries_;
    std::optional<Id> reserve(Credits,Credits,Credits,VersionLifetime*,Id producer);
    Entry& get(Id);
    void erase(Id);
};
}

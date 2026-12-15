#pragma once
#include <array>
#include <atomic>
#include <compare>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <span>
#include <vector>

namespace hetero {
inline constexpr uint32_t contract_version=2;
// Numeric task labels are not completion or ticket identities.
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
class CreditLedger;
class CompletionEvent;
// A ledger creates a fresh operation object for each submission. Shared
// identity keeps both generation and operation alive while proofs exist;
// numeric task labels may be reused without accepting a stale proof.
class Operation {
public:
    Operation(const Operation&)=default;
    Operation& operator=(const Operation&)=default;
    Id task()const noexcept{return state_->task;}
    bool operator==(const Operation& o)const noexcept{return state_==o.state_;}
    bool same_domain(const Operation& o)const noexcept{return state_->domain==o.state_->domain;}
private:
    friend class CreditLedger;
    friend class CompletionEvent;
    friend class VersionLifetime;
    struct State {
        State(std::shared_ptr<const int> d,Id t):domain(std::move(d)),task(t){}
        const std::shared_ptr<const int> domain;
        const Id task;
        std::atomic<bool> admitted{false},event_bound{false};
    };
    explicit Operation(std::shared_ptr<const int> d,Id task):state_(std::make_shared<State>(std::move(d),task)){}
    std::shared_ptr<State> state_;
};
class Ticket {
public:
    Ticket(const Ticket&)=default;
    Ticket& operator=(const Ticket&)=default;
private:
    friend class CreditLedger;
    Ticket(Id id,const Operation& op):id_(id),op_(op){}
    Id id_;
    Operation op_;
};
class CompletionProof {
public:
    Id task()const noexcept{return op_.task();}
    bool matches(const Operation& op)const noexcept{return op_==op;}
private:
    friend class CompletionEvent;
    explicit CompletionProof(const Operation& op):op_(op){}
    Operation op_;
};
// Provider owns actual completion. One admitted operation can bind
// exactly one event; failure is not permission to resubmit that identity.
class CompletionEvent {
public:
    explicit CompletionEvent(const Operation&);
    virtual ~CompletionEvent()=default;
    CompletionEvent(const CompletionEvent&)=delete;
    CompletionEvent& operator=(const CompletionEvent&)=delete;
    std::optional<CompletionProof> proof();
    Id task()const noexcept{return op_.task();}
    virtual EventStatus poll()=0;
    virtual bool quiesce() noexcept=0;
private:
    Operation op_;
};
// submit consumes/copies descriptors before return; backing data leases
// stay live until certified completion or safe quiescence.
struct Submission {Id implementation;Operation operation;std::span<const DataAccess> accesses;std::span<const std::byte> payload;};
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
    explicit VersionLifetime(DataVersion id,const Operation& producer);
    VersionLifetime(const VersionLifetime&)=delete;
    VersionLifetime& operator=(const VersionLifetime&)=delete;
    DataVersion id()const noexcept{return id_;}
    void publish(const CompletionProof&);
    void acquire(const Operation& consumer);
    void release(const Operation& consumer,const CompletionProof&);
    void seal();
    void commit();
    bool can_retire()const noexcept;
    bool available()const noexcept{return published_&&!retired_&&!quarantined_;}
    void retire();
    void quarantine()noexcept{quarantined_=true;}
private:
    DataVersion id_;
    Operation producer_;
    friend class CreditLedger;
    bool published_{},sealed_{},committed_{},retired_{},quarantined_{};
    std::map<Id,std::pair<Operation,bool>> readers_;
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
    Operation operation(Id task)const;
    std::optional<Ticket> admit(Credits work,const Operation& producer);
    // output must outlive its ticket (runtime owns the version registry).
    std::optional<Ticket> admit_retained(Credits work,Credits retained,Credits release,VersionLifetime& output);
    void complete(const Ticket& ticket,const CompletionProof&);
    void begin_release(const Ticket& ticket,const VersionLifetime& version,const Operation& release_task);
    void finish_release(const Ticket& ticket,const CompletionProof&,VersionLifetime& version);
    void quarantine(const Ticket& ticket);
    const Credits& capacity()const noexcept{return caps_;}
    const Credits& used()const noexcept{return used_;}
    size_t live()const noexcept{return entries_.size();}
private:
    enum class State:uint8_t {running,retained,releasing,quarantined};
    struct Entry {Credits charged{},post_completion{};std::optional<DataVersion> output;VersionLifetime* owner{};Operation producer;std::optional<Operation> release_task;State state{};};
    const std::shared_ptr<const int> domain_=std::make_shared<const int>(0);
    Credits caps_,used_{};
    Id next_=1;
    std::map<Id,Entry> entries_;
    std::optional<Ticket> reserve(Credits,Credits,Credits,VersionLifetime*,const Operation& producer);
    Entry& get(const Ticket&);
    void erase(const Ticket&);
};
}

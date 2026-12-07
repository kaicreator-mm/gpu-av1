#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <vector>
namespace gav1 {
// Owner-thread registry for allocation/replica lifetimes. No physical
// allocation or transfer in this model. Backend owns storage and certifies
// actual completion before publish/end_read; incomplete work quarantined.
enum class Location:uint8_t {host,pinned,device};
struct DataId {uint64_t session,epoch,object,version;bool operator==(const DataId&)const=default;};
struct Replica {uint32_t slot;uint64_t generation,registry;bool operator==(const Replica&)const=default;};
struct ReplicaInfo {DataId data;Location location;size_t bytes;uint64_t token;};
class Residency {
public:
    Residency(size_t slots,std::array<size_t,3> caps);
    Residency(const Residency&)=delete;
    Residency& operator=(const Residency&)=delete;
    Replica reserve(DataId,Location,size_t bytes,uint64_t allocation_token);
    // One replica per data/location; no duplicate transfer admission.
    Replica find(DataId,Location)const;
    void publish(Replica,uint64_t producer_event);
    ReplicaInfo begin_read(Replica,uint64_t consumer);
    void end_read(Replica,uint64_t consumer);
    void retire(Replica);
    void poison() noexcept{failed_=true;}
    std::array<size_t,3> used()const noexcept{return used_;}
    size_t live()const noexcept{return live_;}
private:
    struct Slot {uint64_t gen{};ReplicaInfo info{};bool live{},ready{};uint64_t event{};std::array<uint64_t,8> readers{};};
    std::vector<Slot> slots_;
    std::array<size_t,3> caps_,used_{};
    size_t live_{};bool failed_{};uint64_t id_{};
    Slot& get(Replica);
};
}

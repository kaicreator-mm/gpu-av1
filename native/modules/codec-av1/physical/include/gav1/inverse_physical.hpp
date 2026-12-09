#pragma once
#include "gav1/key_encoder.hpp"
#include "hetero/host_profile.hpp"
#include <memory>
namespace gav1 {
struct InverseRouteStats {
    uint64_t batches{},blocks{},gpu_launches{},proofs{},transfers{},h2d{},d2h{},commits{},retired{},compared{},failed_wire{};
    uint64_t peak_device_bytes{},peak_pinned_bytes{},scratch_per_block{},wall_ns{};
};
// Actual bounded mandatory inter inverse provider. Persistent driver
// owner; each sealed batch has a separate generated checked plan.
// Caller must hold idle V100 lease and have no other active ledger.
class InversePhysicalSession {
public:
    InversePhysicalSession(const char* cubin,const char* cpu_oracle,const hetero::HostSnapshot&,const hetero::ResourceProfile&);
    ~InversePhysicalSession();
    InversePhysicalSession(const InversePhysicalSession&)=delete;
    InversePhysicalSession& operator=(const InversePhysicalSession&)=delete;
    void execute(std::span<const int>,std::span<int>,unsigned,bool fault=false);
    bool close()noexcept;
    const InverseRouteStats& stats()const noexcept;
    bool failed()const noexcept;
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}

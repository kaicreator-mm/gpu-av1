#pragma once
#include "hetero/planner.hpp"
namespace hetero {
using ReplicaKey=std::pair<DataVersion,Id>;
struct DevicePlanStats {
    uint64_t computes{},transfers{},commits{},proofs{},retired{},reader_releases{},
             peak_active{},denials{},wait_ns{},planning_ns{},setup_ns{},dispatch_ns{},wall_ns{},
             epochs{},ready_probes{},event_polls{},cpu_waits{};
    uint64_t h2d{},d2h{},d2d{};
    Credits resident{},peak{},terminal{};
};
// Single owner. prepare validates and allocates exact planned replicas
// plus bounded backing before any work is launched. The caller supplies
// a separately reserved control envelope. No nested admission ledger.
class DevicePlanBackend {
public:
    virtual ~DevicePlanBackend()=default;
    virtual Credits prepare(const PlanRequest&,const ExecutionPlan&)=0;
    virtual bool available(const PlanStep&)const=0;
    virtual std::unique_ptr<CompletionEvent> submit(const PlanStep&,const Operation&,std::span<const DataAccess>)=0;
    // Optional CPU completion notification; sample before polling.
    virtual std::optional<uint64_t> cpu_epoch()const{return {};}
    virtual void wait_cpu(uint64_t){}
    virtual void retire(ReplicaKey)=0;
    virtual void finish()=0;
    virtual bool abort()noexcept=0;
};
// Sealed bounded plan. Multi-epoch backing may alias only across
// actual completed epoch boundaries; the backend prepares exact peak
// physical storage and owns the alias mapping. Estimates never authorize
// publication or reuse. No implicit fused transfer or retained provider.
enum class DeviceDispatch { scan, queues };
DevicePlanStats execute_device_plan(PlanRequest,uint64_t control_bytes,DevicePlanBackend&,bool serialized=false,DeviceDispatch dispatch=DeviceDispatch::queues);
}

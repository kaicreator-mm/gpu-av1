#pragma once
#include "hetero/planner.hpp"
namespace hetero {
using ReplicaKey=std::pair<DataVersion,Id>;
struct DevicePlanStats {
    uint64_t computes{},transfers{},commits{},proofs{},retired{},reader_releases{},
             peak_active{},denials{},wait_ns{},planning_ns{},setup_ns{},dispatch_ns{},wall_ns{};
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
    virtual void retire(ReplicaKey)=0;
    virtual void finish()=0;
    virtual bool abort()noexcept=0;
};
// Initially one fully precharged sealed epoch. Actual ready edges and
// replica proof obligations drive execution; estimates never do.
// No implicit fused transfer, retained-provider or cross-epoch reuse.
DevicePlanStats execute_device_plan(PlanRequest,uint64_t control_bytes,DevicePlanBackend&,bool serialized=false);
}

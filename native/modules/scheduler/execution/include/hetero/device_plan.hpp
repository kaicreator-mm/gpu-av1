#pragma once
#include "hetero/planner.hpp"
#include <functional>
namespace hetero {
using ReplicaKey=std::pair<DataVersion,Id>;
// One exclusive whole physical slot, identified within the backend's
// actual allocation. A slot cannot be shared across storage IDs, or
// used for replicas of unequal sizes. No subrange aliasing in this mode.
struct ReplicaSlot {ReplicaKey replica;uint64_t slot{},bytes{};};
struct DeviceWork {
    Credits work{},kept{},release{};
    std::optional<DataVersion> retained;
};
struct DeviceStepTrace {
    Id task{},device{},implementation{};
    uint64_t ready_ns{},admit_ns{},producer_proof_ns{},release_submit_ns{},final_proof_ns{},done_ns{};
};
// Owner-observed admission-to-final-proof interval, including provider
// submit, waiting and (for retained routes) actual release. Not kernel
// activity. Emitted only after finalization and retirement accounting.
struct DeviceObservation {
    size_t step{};
    StepKind kind{};
    DeviceKind device_kind{};
    Id task{},operation{},implementation{},device{},from{},to{};
    uint64_t items{},bytes{},elapsed_ns{};
    uint32_t lanes{};
    bool retained{};
    Id route_cost_version{};
};
// Only an unadmitted ready compute may change route, within its
// immutable physical plan or explicitly pre-bound resident alternatives.
struct DeviceRouteChoice {Id device{},implementation{},cost_version{};};
using DeviceRouteSelector=std::function<std::optional<DeviceRouteChoice>(const PlanStep&,std::span<const Variant>)>;
using DeviceObserver=std::function<void(const DeviceObservation&)>;
struct DevicePlanStats {
    uint64_t computes{},transfers{},commits{},proofs{},retired{},reader_releases{},
             peak_active{},denials{},wait_ns{},planning_ns{},setup_ns{},dispatch_ns{},wall_ns{},
             epochs{},ready_probes{},event_polls{},cpu_waits{};
    uint64_t h2d{},d2h{},d2d{};
    Credits resident{},peak{},terminal{};
    uint64_t completed_steps{},retained{},estimated_ns{},dependency_edges{},alias_edges{},cross_epoch_launches{},physical_slots{};
    std::vector<DeviceStepTrace> trace;
    uint64_t priority_passes{},priority_reorders{},priority_ns{};
    uint64_t prepared_alternatives{},cross_storage_changes{},route_changes{},route_rejections{},live_at_route_change{},route_policy_ns{};
};
// Single owner. prepare validates and allocates exact planned replicas
// plus bounded backing before any work is launched. The caller supplies
// a separately reserved control envelope. No nested admission ledger.
class DevicePlanBackend {
public:
    virtual ~DevicePlanBackend()=default;
    // Pure route binding; no device operations before prepare/admission.
    // Composite retained output is internal to the capability; external
    // version writes and DMA/commit steps remain ordinary operations.
    virtual DeviceWork describe(const PlanStep& s){return {s.charge,{},{},{}};}
    // Opt-in pure binding of an alternative for a sealed single-epoch,
    // read-only graph with pre-resident inputs. All backing must already
    // be covered by prepare and the control envelope. No launches here.
    virtual std::optional<DeviceWork> describe_alternative(const PlanStep&,const PlanStep&){return {};}
    virtual Credits prepare(const PlanRequest&,const ExecutionPlan&)=0;
    // Rolling mode requires a complete immutable mapping of the actual
    // prepared backing. Called after prepare, before any submission.
    virtual std::vector<ReplicaSlot> replica_slots()const{return {};}
    // Opt-in, side-effect-free certificate: both routes are already
    // supported by prepared backing. No new allocations or operations.
    virtual bool can_rebind(const PlanStep&,const PlanStep&)const{return false;}
    virtual bool available(const PlanStep&)const=0;
    virtual std::unique_ptr<CompletionEvent> submit(const PlanStep&,const Operation&,std::span<const DataAccess>)=0;
    virtual std::unique_ptr<CompletionEvent> release(const PlanStep&,const Operation&){return {};}
    virtual void finalize(const PlanStep&){}
    // Optional CPU completion notification; sample before polling.
    virtual std::optional<uint64_t> cpu_epoch()const{return {};}
    virtual void wait_cpu(uint64_t){}
    virtual void retire(ReplicaKey)=0;
    virtual void finish()=0;
    virtual bool abort()noexcept=0;
};
// Sealed bounded plan. Barrier mode preserves epoch barriers. Rolling
// mode reconstructs semantic/replica dependencies and verifies every
// physical slot reuse against actual prior retirement obligations.
// Backend owns backing and enforces the certified mapping. Estimates never authorize
// publication or reuse. Explicit internal retained routes keep the same
// ticket and lane through the final proof. Zero control is only valid
// when the caller has already deducted a separate control envelope.
enum class DeviceDispatch { scan, queues };
enum class DeviceExecution { epoch_barrier, rolling };
DevicePlanStats execute_device_plan(PlanRequest,uint64_t control_bytes,DevicePlanBackend&,bool serialized=false,DeviceDispatch dispatch=DeviceDispatch::queues,bool trace=false,DeviceExecution execution=DeviceExecution::epoch_barrier,DeviceObserver observe={},DeviceRouteSelector select={});
// Rebuild and compare the complete expected plan BEFORE backend describe,
// prepare or any operation. No online route changes in this entry.
DevicePlanStats execute_device_plan_checked(PlanRequest,uint64_t control_bytes,const ExecutionPlan&,DevicePlanBackend&,bool serialized=false,DeviceDispatch dispatch=DeviceDispatch::queues,bool trace=false,DeviceExecution execution=DeviceExecution::rolling,DeviceObserver observe={});
// Opt-in only on the checked rolling per-device path. The supplied
// remaining-path ranks must exactly match the regenerated plan.
// Reserve this additional scratch within the original control envelope
// BEFORE generating the plan; it is not a second ledger or admission.
inline constexpr size_t device_priority_max_steps=1024;
inline constexpr uint64_t device_priority_control_bytes=32*1024;
struct DeviceReadyPriority {
    std::span<const uint64_t> remaining_ns;
    size_t prefix{};
};
DevicePlanStats execute_device_plan_prioritized(PlanRequest,uint64_t control_bytes,
    const ExecutionPlan&,DevicePlanBackend&,DeviceReadyPriority,bool trace=false,DeviceObserver observe={});
}

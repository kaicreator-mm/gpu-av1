#include "hetero/generated_execution.hpp"
#include <stdexcept>
#include <utility>
namespace hetero {
DevicePlanStats execute_generated_plan(const PhysicalResult& physical,DevicePlanBackend& backend,
    bool serialized,DeviceDispatch dispatch,bool trace,DeviceExecution execution,DeviceObserver observe){
    auto owner=physical.request;
    if(physical.status!=PhysicalStatus::valid||!owner||physical.plan.status!=PlanStatus::ok)
        throw std::logic_error("invalid generated physical result");
    return execute_device_plan_checked(owner->execution_view(),owner->control_bytes(),
        physical.plan,backend,serialized,dispatch,trace,execution,std::move(observe));
}
}

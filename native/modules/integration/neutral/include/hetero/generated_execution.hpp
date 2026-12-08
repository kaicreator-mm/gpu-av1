#pragma once
#include "hetero/physical_graph.hpp"
#include "hetero/device_plan.hpp"
namespace hetero {
// Consume an owning G03 result. Cost estimates never grant admission;
// actual backend registration, allocation, and proof remain authoritative.
// Keep a shared owner alive through synchronous completion or abort.
DevicePlanStats execute_generated_plan(const PhysicalResult&,DevicePlanBackend&,
    bool serialized=false,DeviceDispatch dispatch=DeviceDispatch::queues,
    bool trace=false,DeviceExecution execution=DeviceExecution::rolling,DeviceObserver observe={});
}

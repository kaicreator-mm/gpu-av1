#pragma once
#include "hetero/planner.hpp"
namespace hetero {
// Static backing assignment only. Checked rolling execution must
// independently validate the plan, actual backing and retirement proofs.
enum class EpochSlotStatus:uint8_t {valid,invalid,bounds,unsupported};
struct EpochSlotBinding {
    DataVersion version;Id storage{};uint64_t slot{},bytes{};
};
struct EpochSlotLayout {
    EpochSlotStatus status=EpochSlotStatus::invalid;
    std::vector<EpochSlotBinding> bindings;
    Credits footprint{};
    size_t slots{},reuses{};
};
EpochSlotLayout make_epoch_slot_layout(const PlanRequest&,const ExecutionPlan&);
}

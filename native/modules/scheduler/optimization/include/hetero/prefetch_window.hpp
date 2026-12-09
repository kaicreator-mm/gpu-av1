#pragma once
#include "hetero/planner.hpp"
namespace hetero {
// Bounded research candidate for existing whole H2D copies in later
// epochs. No new copy, allocation, dependency or early reader proof.
// Rolling execution still independently checks actual slot ownership.
struct PrefetchCopy {size_t step{},epoch{},consumer{};uint64_t bytes{};};
enum class PrefetchStatus:uint8_t {candidate,no_change,budget,invalid};
struct PrefetchWindow {PrefetchStatus status=PrefetchStatus::invalid;std::vector<PrefetchCopy> copies;uint64_t bytes{};};
PrefetchWindow planned_prefetch_window(const PlanRequest&,const ExecutionPlan&,size_t max_copies=64,uint64_t max_bytes=UINT64_MAX);
}

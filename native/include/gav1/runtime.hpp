#pragma once
#include <cstdint>
#include <functional>
#include <vector>
namespace gav1 {
// Fixed graph per bounded window. Worker callbacks do only independent
// computation. Commit callbacks run on caller thread in declared index order.
// Dependencies refer to completed computation, not committed state.
struct RuntimeTask {
    std::vector<uint32_t> dependencies;
    std::function<void()> compute;
    std::function<void()> commit;
};
struct RuntimeStats {
    size_t tasks{},workers{},peak_in_flight{};
    std::vector<uint32_t> completion_order,commit_order;
};
RuntimeStats run_ready_graph(const std::vector<RuntimeTask>&,size_t workers,size_t max_tasks);
}

#pragma once
#include "gav1/runtime.hpp"
#include <memory>
namespace gav1 {
// Bounded persistent CPU executor. One submitting owner; callbacks cannot
// reenter run(). Workers never call commit or mutate codec-owned state.
struct ExecutionTask {
    RuntimeTask work;
    std::vector<uint32_t> committed_dependencies;
};
class Executor {
public:
    Executor(size_t workers,size_t max_tasks);
    ~Executor();
    Executor(const Executor&)=delete;
    Executor& operator=(const Executor&)=delete;
    RuntimeStats run(const std::vector<ExecutionTask>&);
    bool poisoned() const noexcept;
private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};
}

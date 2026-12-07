#pragma once
#include "gav1/score.h"
#include "hetero/cpu_provider.hpp"
#include <array>
namespace gav1 {
// Codec-owned stable inputs/outputs. The runtime sees only the neutral
// task, data identities and a copied group index. Storage remains live
// until all actual provider events have completed or been quiesced.
struct CpuScoreWork {
    uint32_t count{},qindex{},pixels{};
    hetero::DataVersion identity{}; // explicit version for a recycled slot
    std::array<uint8_t,4096> source{},prediction{};
    std::array<gav1_sparse_coeff,2> coeff{};
    std::array<gav1_score_result,2> result{};
};
class CpuScoreAdapter {
public:
    CpuScoreAdapter(const char* pinned_algorithm,std::span<CpuScoreWork> work);
    CpuScoreAdapter(const char* pinned_algorithm,std::span<CpuScoreWork* const> slots);
    ~CpuScoreAdapter();
    CpuScoreAdapter(const CpuScoreAdapter&)=delete;
    CpuScoreAdapter& operator=(const CpuScoreAdapter&)=delete;
    hetero::CpuImplementation implementation(hetero::Id id);
private:
    using Inverse=int(*)(const int*,int*,unsigned,int);
    void* library_{};Inverse inverse_{};std::vector<CpuScoreWork*> work_;
    void load(const char*);
    void execute(int,std::span<const hetero::DataAccess>,std::span<const std::byte>);
};
}

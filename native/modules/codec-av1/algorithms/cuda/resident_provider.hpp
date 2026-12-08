#pragma once
#include "gav1/cuda_provider.hpp"
#include "hetero/contracts.hpp"
#include <thread>
#include <functional>
#include <stdexcept>
namespace gav1 {
// Fixed-pair codec adapter for the neutral Provider contract. The
// coordinator owns semantic publication, S01 credits and version leases;
// this adapter owns the physical resident slot through dependent gather.
// Single owner, one staged request. No raw pointer payload or fallback.
class ResidentProvider final:public hetero::Provider {
    using Version=hetero::DataVersion;
    using Op=hetero::Operation;
    using Access=hetero::DataAccess;
    struct State;
public:
    static constexpr hetero::Id score_id=1,gather_id=2,best_id=3;
    class Score {
        friend class ResidentProvider;
        Version id_;
        uint64_t bytes_{};
        std::vector<unsigned> sizes_,counts_;
        std::shared_ptr<ResidentBatch> batch_;
        std::vector<ResidentSummary> summary_;
        bool ready_{},gathered_{};
        explicit Score(Version id):id_(id){}
    public:
        Version id()const noexcept{return id_;}
        uint64_t bytes()const noexcept{return bytes_;}
        std::span<const ResidentSummary> summaries()const;
    };
    class Gather {
        friend class ResidentProvider;
        std::shared_ptr<std::vector<gav1_score_result>> results_;
        bool ready_{};
    public:
        std::span<const gav1_score_result> results()const;
    };
    ResidentProvider(const char* cubin,const hetero::ResourceProfile& profile,
                     Version source_id,Version ref_id,uint32_t w,uint32_t h,
                     std::span<const uint8_t> source,std::span<const uint8_t> ref,
                     unsigned max_slots,unsigned max_groups,bool prefetch=false);
    ~ResidentProvider()override;
    ResidentProvider(const ResidentProvider&)=delete;
    ResidentProvider& operator=(const ResidentProvider&)=delete;
    std::shared_ptr<const Score> stage_score(const Op&,Version output,std::span<const ResidentGroup>);
    std::shared_ptr<const Score> stage_score_pair(const Op&,Version output,Version source,Version ref,std::span<const ResidentGroup>);
    std::shared_ptr<const Gather> stage_best_pair(const Op&,Version output,Version source,Version ref,std::span<const ResidentGroup>);
    std::shared_ptr<const Gather> stage_gather(const Op&,Version score,Version output,std::span<const uint32_t>);
    std::span<const Access> staged_accesses()const;
    void cancel_stage();
    void advance_pair(Version source_id,Version expected_ref,std::span<const uint8_t> source);
    void rotate_after_readers(Version source_id,Version expected_ref,std::span<const uint8_t> source);
    void prefetch_pair(Version source_id,Version expected_ref,std::span<const uint8_t> source);
    void finish_prefetch();
    void enable_completion_signal(std::shared_ptr<hetero::CompletionSignal>);
    std::unique_ptr<hetero::CompletionEvent> submit_prefetch(const Op&,Version source,Version ref,std::span<const uint8_t>);
    std::unique_ptr<hetero::CompletionEvent> submit(const hetero::Submission&)override;
    CudaFrontierStats stats()const;
    void enable_timeline(size_t capacity);
    const CudaTimeline& timeline()const;
    void close();
    bool abort()noexcept;
private:
    struct Command {
        Op op;
        hetero::Id implementation;
        std::vector<Access> accesses;
        std::function<void()> launch;
        std::function<bool()> ready;
    };
    std::shared_ptr<State> state_;
    std::unique_ptr<Command> staged_;
};
}

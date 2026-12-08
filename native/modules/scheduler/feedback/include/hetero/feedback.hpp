#pragma once
#include "hetero/cpu_graph.hpp"
#include <map>
namespace hetero {
// Costs are scoped to the owner, physical profile and effective lane cap.
// Worker elapsed time is not a hardware activity counter.
struct FeedbackKey {
    Id operation{},implementation{},device{};
    uint64_t items{};
    unsigned lanes{};
    auto operator<=>(const FeedbackKey&)const=default;
};
struct FeedbackEstimate {
    Cost cost{};
    uint64_t samples{},p50_ns{},p90_ns{};
    Id version{};
};
class FeedbackBook {
    friend class DeviceFeedbackSession;
    struct Record {
        FeedbackEstimate estimate;
        Cost seed;
        std::vector<uint64_t> pending,previous;
        int direction{};
        unsigned streak{};
    };
    std::map<FeedbackKey,Record> rows_;
    Id version_=1;
public:
    void seed(FeedbackKey,Cost);
    // Caller supplies a sample only after actual provider proof.
    bool observe(FeedbackKey,uint64_t elapsed_ns);
    Cost estimate(FeedbackKey,Cost fallback)const;
    Id version()const noexcept{return version_;}
    std::map<FeedbackKey,FeedbackEstimate> snapshot()const;
};
struct FeedbackTrace {
    Id task{},implementation{},plan_generation{},cost_version{};
    unsigned lanes{};
    uint64_t elapsed_ns{};
};
struct FeedbackStats {
    Id cost_version{},plan_generation{};
    uint64_t proofs{},computed{},retired{},reader_releases{},updates{},replans{},planning_ns{},wall_ns{},
        cap_changes{},deferred{},live_at_change{},preserved{},peak_active{},resident_bytes{};
    Credits terminal{};
    CpuStats provider{};
    std::map<Id,uint64_t> implementation_runs;
    std::vector<FeedbackTrace> trace;
    std::map<FeedbackKey,FeedbackEstimate> costs;
};
using AdmissionUpdate=std::function<unsigned(uint64_t completed,unsigned current)>;
using FeedbackResult=std::function<void(Id,std::span<const GraphAccess>)>;
// Bounded CPU composition over accepted S02/S01/R01. Whole immutable
// versions, one storage/device, single-writer/no commit domains. External
// inputs are copied and immutable. Actual events authorize publication.
// All backing reserved once; no migration or mid-flight ticket changes.
// Callback may lower/restore effective CPU lanes, never increase authority.
// Result callback runs on owner after proof, before semantic publication.
FeedbackStats execute_feedback_cpu(PlanRequest,uint64_t control_reservation,
    std::span<const GraphInput>,std::vector<GraphImplementation>,FeedbackResult,
    AdmissionUpdate={});
}

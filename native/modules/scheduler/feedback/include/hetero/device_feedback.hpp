#pragma once
#include "hetero/feedback.hpp"
#include "hetero/device_plan.hpp"
#include <iosfwd>
namespace hetero {
// A session owns costs for one declared workload/profile/provider scope.
// No hardware-active time, no implicit transfer of learned costs to a
// different profile, and no independent admission or publication authority.
struct DeviceFeedbackResult {
    Id window{},cost_before{},cost_after{};
    uint64_t updates{},feedback_ns{},measured_variants{};
    DevicePlanStats execution;
    std::vector<DeviceObservation> observations;
};
class DeviceFeedbackSession {
    Id scope_{},last_window_{};
    uint64_t control_{};
    bool busy_{},serialized_{},live_replan_{};
    DeviceExecution execution_{};
    std::vector<uint64_t> topology_;
    FeedbackBook book_;
    std::map<FeedbackKey,std::vector<uint64_t>> signatures_;
public:
    DeviceFeedbackSession(Id scope,const PlanRequest&,uint64_t control,
        DeviceExecution=DeviceExecution::rolling,bool serialized=false,bool live_replan=false);
    // Each request is a new, sealed frontier with caller-owned input and
    // backend. Backing and transfer topology never change. Optional
    // live policy can replace ready unadmitted ordinary computes with
    // equivalent equal-charge same-kind/storage routes. A sealed
    // single-epoch read-only graph may additionally switch between
    // explicitly prepared pre-resident alternatives, including retained
    // routes with different charges. Costs commit only after finish.
    DeviceFeedbackResult execute(Id scope,Id window,PlanRequest,DevicePlanBackend&);
    // Persist completed cost versions only. Caller must authenticate the
    // catalog bytes/evidence independently; a matching digest label is
    // not authentication. Restore only into a fresh exact-scope session.
    void write_snapshot(std::ostream&,const std::string& evidence_sha256)const;
    void restore_snapshot(std::istream&,const std::string& expected_evidence_sha256);
    Id cost_version()const noexcept{return book_.version();}
    std::map<FeedbackKey,FeedbackEstimate> costs()const{return book_.snapshot();}
};
}

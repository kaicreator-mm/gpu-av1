#include "hetero/session_choice.hpp"
#include <algorithm>
namespace hetero {
namespace {
bool valid(const SessionScope& x){return x.hardware&&x.provider&&x.toolchain&&x.workload&&x.pressure&&x.protocol&&x.windows&&x.windows<=8;}
bool pass(std::array<uint32_t,3> a){
    if(std::any_of(a.begin(),a.end(),[](auto x){return !x||x>10000000;}))return false;
    std::sort(a.begin(),a.end());return a[1]<=950000&&a[2]<=980000;
}
}
SessionDecision choose_session(const SessionScope& s,const SessionAdmission& a,std::span<const SessionEvidence> es)noexcept{
    if(!valid(s)||es.size()>64)return {};
    if(!a.lease||!a.quiescent_owner)return {SessionChoice::hold,SessionReason::owner_unavailable};
    if(!a.context_capability||!a.allow_retention||s.windows<2||!a.reserved_bytes||a.reserved_bytes>a.available_bytes)
        return {SessionChoice::cold,SessionReason::pressure};
    const SessionEvidence* found=nullptr;
    for(const auto& e:es)if(e.scope==s){
        if(found)return {SessionChoice::cold,SessionReason::ambiguous};
        found=&e;
    }
    if(!found||!found->calibration_receipt||!found->holdout_receipt||found->calibration_receipt==found->holdout_receipt||
       !found->calibration_dataset||!found->holdout_dataset||found->calibration_dataset==found->holdout_dataset)
        return {SessionChoice::cold,SessionReason::unknown};
    if(!pass(found->calibration)||!pass(found->holdout))return {SessionChoice::cold,SessionReason::negative,found->holdout_receipt};
    return {SessionChoice::context_module,SessionReason::matched,found->holdout_receipt};
}
bool SealedSessionGuard::begin(Id id)noexcept{
    if(poisoned_||closed_||active_||!limit_||limit_>8||completed_>=limit_||!id||id<=last_)return false;
    active_=last_=id;return true;
}
bool SealedSessionGuard::seal(Id id,const DevicePlanStats& s,size_t steps,size_t replicas,bool released,bool verified)noexcept{
    if(poisoned_||closed_||!active_||active_!=id||!steps||!replicas||s.terminal!=Credits{}||s.proofs!=steps||s.completed_steps!=steps||s.retired!=replicas||!released||!verified){
        fail();return false;
    }
    active_=0;++completed_;return true;
}
bool SealedSessionGuard::close()noexcept{
    if(poisoned_||closed_||active_||completed_!=limit_){fail();return false;}
    closed_=true;return true;
}
}

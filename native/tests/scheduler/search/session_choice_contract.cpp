#include "hetero/session_choice.hpp"
#include <iostream>
#include <stdexcept>
using namespace hetero;
int main(){
    size_t checks=0;auto need=[&](bool x){++checks;if(!x)throw std::runtime_error("session contract "+std::to_string(checks));};
    SessionScope scope{1,2,3,4,5,6,2};
    SessionAdmission a{true,true,true,true,32,64};
    SessionEvidence e{scope,11,12,21,22,{940000,949000,960000},{940000,945000,960000}};
    std::array<SessionEvidence,1> es{e};
    need(choose_session(scope,a,es).choice==SessionChoice::context_module);
    auto other=scope;other.workload=7;need(choose_session(other,a,es).reason==SessionReason::unknown);
    other=scope;other.pressure=7;need(choose_session(other,a,es).choice==SessionChoice::cold);
    other=scope;other.provider=7;need(choose_session(other,a,es).choice==SessionChoice::cold);
    other=scope;other.windows=3;need(choose_session(other,a,es).choice==SessionChoice::cold);
    es[0].calibration[1]=955000;es[0].calibration[0]=951000;need(choose_session(scope,a,es).reason==SessionReason::negative);
    es[0]=e;es[0].holdout[2]=981000;need(choose_session(scope,a,es).reason==SessionReason::negative);
    es[0]=e;es[0].holdout_dataset=21;need(choose_session(scope,a,es).reason==SessionReason::unknown);
    es[0]=e;es[0].holdout_receipt=11;need(choose_session(scope,a,es).reason==SessionReason::unknown);
    std::array<SessionEvidence,2> duplicate{e,e};need(choose_session(scope,a,duplicate).reason==SessionReason::ambiguous);
    es[0]=e;a.available_bytes=31;need(choose_session(scope,a,es).reason==SessionReason::pressure);
    a.available_bytes=64;a.allow_retention=false;need(choose_session(scope,a,es).choice==SessionChoice::cold);
    a.allow_retention=true;a.lease=false;need(choose_session(scope,a,es).choice==SessionChoice::hold);
    a.lease=true;a.quiescent_owner=false;need(choose_session(scope,a,es).choice==SessionChoice::hold);
    a.quiescent_owner=true;need(choose_session(scope,a,{}).reason==SessionReason::unknown);
    DevicePlanStats s{};s.proofs=s.completed_steps=3;s.retired=4;
    SealedSessionGuard good(2);need(good.begin(1));need(!good.begin(2));need(good.seal(1,s,3,4,true,true));
    need(!good.begin(1));need(good.begin(2));need(good.seal(2,s,3,4,true,true));need(good.close());need(!good.begin(3));
    SealedSessionGuard bad(2);need(bad.begin(1));s.terminal[Resource::task_slots]=1;
    need(!bad.seal(1,s,3,4,true,true));need(bad.poisoned()&&!bad.begin(2));s.terminal=Credits{};
    SealedSessionGuard fault(2);need(fault.begin(1));need(fault.seal(1,s,3,4,true,true));need(fault.begin(2));fault.fail();
    need(fault.poisoned()&&fault.completed()==1&&!fault.seal(2,s,3,4,true,true)&&!fault.begin(3));
    SealedSessionGuard owner(2);need(owner.begin(1));need(!owner.seal(1,s,3,4,false,true)&&owner.poisoned());
    SealedSessionGuard oracle(2);need(oracle.begin(1));need(!oracle.seal(1,s,3,4,true,false)&&oracle.poisoned());
    std::cout<<"session choice: "<<checks<<" checks\n";
}

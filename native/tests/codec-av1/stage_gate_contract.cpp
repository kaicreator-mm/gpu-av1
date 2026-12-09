#include "stage_gate.hpp"
#include <iostream>
using namespace hetero;
using S=AsyncStage;
void need(bool ok){if(!ok)throw std::runtime_error("contract");}
int main(){
    unsigned cases=0;
    for(bool resident:{false,true})for(bool serial:{false,true})for(bool reverse:{false,true}){
        AsyncStageGate g(resident);
        need(!g.ready(S::compute)&&!g.ready(S::download)&&!g.terminal());
        if(!resident&&!serial){
            g.begin(S::descriptor);g.begin(S::frame);
            need(g.pending()==3&&!g.can_retire(0)&&!g.can_retire(5));
            auto first=reverse?S::frame:S::descriptor,second=reverse?S::descriptor:S::frame;
            g.complete(first);need(g.can_retire(reverse?5:0)&&!g.can_retire(reverse?0:5)&&!g.ready(S::compute));
            g.complete(second);
        }else{
            g.begin(S::descriptor,serial);need(!g.ready(S::descriptor));
            if(serial)need(!g.ready(S::frame,true));
            g.complete(S::descriptor);
            if(!resident){g.begin(S::frame,serial);g.complete(S::frame);}
        }
        need(g.ready(S::compute)&&!g.ready(S::download));g.begin(S::compute,serial);
        need(!g.can_retire(2)&&!g.can_retire(3)&&!g.can_retire(4)&&!g.can_retire(6)&&!g.can_retire(7));
        g.complete(S::compute);need(g.can_retire(6)&&g.ready(S::download));g.begin(S::download,serial);
        need(!g.can_retire(1)&&!g.can_retire(3)&&!g.terminal());g.complete(S::download);
        need(g.terminal()&&g.can_retire(1)&&!g.ready(S::download));++cases;
    }
    AsyncStageGate fault(false);fault.begin(S::descriptor);fault.begin(S::frame);fault.fail();
    need(fault.failed()&&!fault.ready(S::compute)&&!fault.can_retire(0)&&!fault.terminal());
    bool rejected=false;try{fault.complete(S::frame);}catch(const std::logic_error&){rejected=true;}need(rejected);
    AsyncStageGate invalid(false);rejected=false;try{invalid.begin(S::compute);}catch(const std::logic_error&){rejected=true;}need(rejected);
    rejected=false;try{invalid.complete(S::descriptor);}catch(const std::logic_error&){rejected=true;}need(rejected);
    need(!invalid.ready(static_cast<S>(99))&&!invalid.can_retire(99));
    std::cout<<"stage schedules="<<cases<<"; independent upload proofs, retirement isolation, failure latch, illegal transitions PASS\n";
}

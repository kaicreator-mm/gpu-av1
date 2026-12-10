#include "resident_frame.hpp"
#include <iostream>
using namespace gav1::r5;using namespace hetero;
class HostDone final:public CompletionEvent {
public:explicit HostDone(const Operation& op):CompletionEvent(op){}
EventStatus poll()override{return EventStatus::complete;}
bool quiesce()noexcept override{return true;}
};
int main(){try{
 unsigned checks=0;auto need=[&](bool b){++checks;if(!b)throw std::runtime_error("resident producer contract");};
 Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=2;CreditLedger ledger(c);
 Credits w{};w[Resource::task_slots]=w[Resource::event_slots]=1;
 for(Id i=1;i<=128;++i){
    auto p=ledger.operation(i*2),q=ledger.operation(i*2);ResidentFrame frame({1,2,i},p);
    need(frame.produced_by(p)&&!frame.produced_by(q)&&!frame.available());
    auto pt=ledger.admit(w,p);need(bool(pt));auto foreign=ledger.operation(i*2+1);auto ft=ledger.admit(w,foreign);need(bool(ft));
    HostDone wrong(foreign);auto fp=wrong.proof();bool rejected=false;try{frame.publish(*fp);}catch(const std::logic_error&){rejected=true;}need(rejected&&!frame.available());ledger.complete(*ft,*fp);
    HostDone right(p);auto pp=right.proof();frame.publish(*pp);ledger.complete(*pt,*pp);frame.commit();frame.seal();need(frame.available()&&frame.can_retire());need(ledger.used()==Credits{}&&ledger.live()==0);
 }
 std::cout<<"B01_IDENTITY checks="<<checks<<" cycles=128 PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

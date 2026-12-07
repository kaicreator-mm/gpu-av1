#include "gav1/continuous.hpp"
#include "gav1/residency.hpp"
#include <atomic>
#include <chrono>
#include <stdexcept>
#include <thread>
using namespace gav1;
void need(bool b){if(!b)throw std::runtime_error("contract");}
template<class F>void reject(F f){bool ok=false;try{f();}catch(const std::exception&){ok=true;}need(ok);}
int main(){
    Continuous s(2,3,30);std::atomic<bool> committed=false,done=false;
    uint64_t a=0,b=0,c=0,d=0;
    need(s.submit({{},10,[]{},[&]{committed=true;}},a));
    need(s.submit({{},10,[&]{while(!committed)std::this_thread::yield();done=true;},[]{}},b));
    need(s.submit({{{a,ReadyAfter::committed}},10,[&]{need(committed);},[]{}},c));
    Job fourth{{{b,ReadyAfter::computed}},10,[&]{need(done);},[]{}};
    need(!s.submit(std::move(fourth),d)&&d==0);
    need(s.progress(true));need(s.submit(std::move(fourth),d));s.drain();
    auto v=s.stats();need(v.admitted==4&&v.committed==4&&v.backpressure==1&&v.peak_bytes==30);
    reject([&]{uint64_t t=0;s.submit({{{99,ReadyAfter::computed}},1,[]{},[]{}},t);});
    Continuous bad(1,2,20);uint64_t t=0;
    need(bad.submit({{},10,[]{throw std::runtime_error("fault");},[]{throw std::runtime_error("must not commit");}},t));
    reject([&]{bad.drain();});need(bad.poisoned());
    reject([&]{bad.submit({{},1,[]{},[]{}},t);});
    Continuous cancelled(1,2,20);bool published=false;
    need(cancelled.submit({{},10,[]{},[&]{published=true;}},t));
    cancelled.cancel();need(cancelled.poisoned()&&!published);
    reject([&]{cancelled.progress(true);});need(!published);
    Residency r(3,{64,32,64});DataId id{1,0,1,1};
    auto h=r.reserve(id,Location::host,32,1);
    reject([&]{r.begin_read(h,1);});reject([&]{r.retire(h);});
    Residency other(3,{64,32,64});auto foreign=other.reserve(id,Location::host,32,1);reject([&]{r.publish(foreign,1);});
    r.publish(h,1);need(r.begin_read(h,2).token==1);reject([&]{r.retire(h);});
    auto g=r.reserve(id,Location::device,32,2);need(r.find(id,Location::device)==g);
    reject([&]{r.reserve(id,Location::device,32,3);});
    reject([&]{r.reserve({1,0,2,1},Location::device,33,3);});
    r.publish(g,2);r.end_read(h,2);r.retire(h);r.retire(g);
    auto h2=r.reserve({1,1,1,1},Location::host,32,3);need(h2.slot==h.slot&&h2.generation!=h.generation);
    reject([&]{r.publish(h,3);});r.publish(h2,3);r.retire(h2);need(r.live()==0&&r.used()==std::array<size_t,3>{});
}

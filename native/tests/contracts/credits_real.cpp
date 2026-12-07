#include "hetero/contracts.hpp"
#include <iostream>
#include <stdexcept>
#include <limits>
using namespace hetero;
void need(bool value,const char* msg){if(!value)throw std::runtime_error(msg);}
template<class F> void rejects(F f){bool ok=false;try{f();}catch(const std::logic_error&){ok=true;}need(ok,"expected rejection");}
Credits credit(uint64_t host,uint64_t device,uint64_t slots){
    Credits c;c[Resource::host_bytes]=host;c[Resource::device_bytes]=device;
    c[Resource::task_slots]=slots;c[Resource::event_slots]=slots;return c;
}
int main(){try{
    // Two producer slots and their reserved dependent release capacity
    // occupy the full admission budget.
    CreditLedger l(credit(64,256,4));VersionLifetime a({1,1,1}),b({1,2,1});
    auto w=credit(16,128,1),r=credit(16,0,1);
    auto x=l.admit_retained(w,r,a),y=l.admit_retained(w,r,b);
    need(x&&y&&l.used()==credit(64,256,4),"retained charge");
    const auto full=l.used();
    need(!l.admit(credit(0,0,1))&&l.used()==full,"ordinary cannot consume release");
    VersionLifetime c({1,3,1});
    need(!l.admit_retained(w,r,c)&&l.used()==full,"atomic admission");
    rejects([&]{l.begin_release(*x,a);});
    l.complete(*x,1);l.complete(*y,2);
    a.publish(1);b.publish(2);a.acquire(11);b.acquire(12);
    rejects([&]{l.begin_release(*x,b);});
    VersionLifetime impostor(a.id());impostor.publish(9);
    rejects([&]{l.begin_release(*x,impostor);});
    l.begin_release(*x,a);l.begin_release(*y,b);
    rejects([&]{l.finish_release(*x,3,a);});
    a.seal();a.commit();
    rejects([&]{a.acquire(13);});
    rejects([&]{l.finish_release(*x,3,a);});
    a.release(11,3);l.finish_release(*x,3,a);
    need(l.used()==credit(32,128,2)&&l.live()==1,"exact credit release");
    rejects([&]{l.complete(*x,4);});
    b.release(12,4);b.seal();
    rejects([&]{l.finish_release(*y,4,b);});
    b.commit();l.finish_release(*y,4,b);
    need(l.used()==Credits{}&&l.live()==0,"all released");
    auto t=l.admit(credit(1,1,1));need(bool(t),"ordinary admit");
    rejects([&]{l.complete(*t,0);});l.quarantine(*t);
    rejects([&]{l.complete(*t,5);});need(l.live()==1,"quarantine retains charge");
    CreditLedger max(credit(std::numeric_limits<uint64_t>::max(),0,2));
    auto huge=max.admit(credit(std::numeric_limits<uint64_t>::max(),0,1));need(bool(huge),"max admit");
    const auto saved=max.used();need(!max.admit(credit(1,0,1))&&max.used()==saved,"overflow safe");
    auto bad=credit(0,0,1);bad[Resource::pinned_bytes]=1;
    rejects([&]{max.admit(bad);});
    need(max.used()==saved,"invalid credits atomic");
    std::cout<<"neutral credits and lifetime PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

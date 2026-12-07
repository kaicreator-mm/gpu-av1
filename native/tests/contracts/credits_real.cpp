#include "hetero/contracts.hpp"
#include <iostream>
#include <stdexcept>
#include <limits>
using namespace hetero;
void need(bool value,const char* msg){if(!value)throw std::runtime_error(msg);}
template<class F> void rejects(F f){bool ok=false;try{f();}catch(const std::logic_error&){ok=true;}need(ok,"expected rejection");}
class TestEvent final:public CompletionEvent{
public:
    EventStatus status=EventStatus::pending;
    explicit TestEvent(Id t):CompletionEvent(t){}
    EventStatus poll()override{return status;}
    bool quiesce()noexcept override{return status!=EventStatus::pending;}
};
CompletionProof done(Id task){TestEvent e(task);e.status=EventStatus::complete;return *e.proof();}
Credits credit(uint64_t host,uint64_t device,uint64_t slots){
    Credits c;c[Resource::host_bytes]=host;c[Resource::device_bytes]=device;
    c[Resource::task_slots]=slots;c[Resource::event_slots]=slots;return c;
}
int main(){try{
    TestEvent ev(1);need(!ev.proof(),"pending not complete");ev.status=EventStatus::failed;need(!ev.proof(),"failed not complete");
    ev.status=EventStatus::complete;need(ev.proof()->task()==1,"proof identity");
    CreditLedger l(credit(64,256,4));VersionLifetime a({1,1,1},1),b({1,2,1},2),c({1,3,1},3);
    auto w=credit(16,128,1),r=credit(16,0,1);
    auto x=l.admit_retained(w,w,r,a),y=l.admit_retained(w,w,r,b);
    need(x&&y&&l.used()==credit(64,256,4),"retained charge");
    const auto full=l.used();
    need(!l.admit(credit(0,0,1),7)&&l.used()==full,"ordinary cannot consume release");
    need(!l.admit_retained(w,w,r,c)&&l.used()==full,"atomic admission");
    rejects([&]{l.begin_release(*x,a,11);});
    rejects([&]{l.complete(*x,done(2));});
    l.complete(*x,done(1));l.complete(*y,done(2));
    rejects([&]{a.publish(done(2));});a.publish(done(1));b.publish(done(2));a.acquire(11);b.acquire(12);
    rejects([&]{l.begin_release(*x,b,11);});
    VersionLifetime impostor(a.id(),1);impostor.publish(done(1));
    rejects([&]{l.begin_release(*x,impostor,11);});
    l.begin_release(*x,a,11);l.begin_release(*y,b,12);
    rejects([&]{l.finish_release(*x,done(11),a);});
    a.seal();a.commit();
    rejects([&]{a.acquire(13);});rejects([&]{a.release(11,done(12));});
    rejects([&]{l.finish_release(*x,done(11),a);});
    a.release(11,done(11));rejects([&]{l.finish_release(*x,done(12),a);});
    l.finish_release(*x,done(11),a);
    need(l.used()==credit(32,128,2)&&l.live()==1,"exact credit release");
    rejects([&]{l.complete(*x,done(4));});
    b.release(12,done(12));b.seal();
    rejects([&]{l.finish_release(*y,done(12),b);});
    b.commit();l.finish_release(*y,done(12),b);
    need(l.used()==Credits{}&&l.live()==0,"all released");
    auto t=l.admit(credit(1,1,1),20);need(bool(t),"ordinary admit");
    rejects([&]{l.complete(*t,done(21));});l.quarantine(*t);
    rejects([&]{l.complete(*t,done(20));});need(l.live()==1,"quarantine retains charge");
    CreditLedger ql(credit(32,128,2));VersionLifetime qv({1,4,1},30);
    auto q=ql.admit_retained(w,w,r,qv);need(bool(q),"quarantine retained");ql.complete(*q,done(30));qv.publish(done(30));ql.quarantine(*q);
    need(!qv.available()&&ql.live()==1,"quarantine version and charge");rejects([&]{qv.acquire(31);});
    Credits limit=credit(128,0,2);limit[Resource::cpu_lanes]=1;
    CreditLedger phased(limit);VersionLifetime pv({1,5,1},40);
    auto producer=credit(96,0,1),keep=credit(16,0,0),release=credit(16,0,1);
    producer[Resource::cpu_lanes]=release[Resource::cpu_lanes]=1;
    auto ph=phased.admit_retained(producer,keep,release,pv);
    need(bool(ph)&&phased.used()[Resource::cpu_lanes]==1&&phased.used()[Resource::host_bytes]==96,"same CPU sequential stage");
    phased.complete(*ph,done(40));pv.publish(done(40));
    need(phased.used()[Resource::host_bytes]==32&&phased.used()[Resource::cpu_lanes]==1,"transient memory returned");
    need(!phased.admit(producer,41),"reserved release lane protected");
    pv.acquire(42);pv.seal();phased.begin_release(*ph,pv,42);pv.release(42,done(42));pv.commit();
    phased.finish_release(*ph,done(42),pv);need(phased.used()==Credits{},"phase retirement");
    CreditLedger max(credit(std::numeric_limits<uint64_t>::max(),0,2));
    auto huge=max.admit(credit(std::numeric_limits<uint64_t>::max(),0,1),1);need(bool(huge),"max admit");
    const auto saved=max.used();need(!max.admit(credit(1,0,1),2)&&max.used()==saved,"overflow safe");
    auto bad=credit(0,0,1);bad[Resource::pinned_bytes]=1;
    rejects([&]{max.admit(bad,3);});need(max.used()==saved,"invalid credits atomic");
    std::cout<<"neutral credits, task-bound completion and lifetime PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

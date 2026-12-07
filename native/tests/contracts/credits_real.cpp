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
    explicit TestEvent(const Operation& op):CompletionEvent(op){}
    EventStatus poll()override{return status;}
    bool quiesce()noexcept override{return status!=EventStatus::pending;}
};
CompletionProof done(const Operation& op){TestEvent e(op);e.status=EventStatus::complete;return *e.proof();}
Credits credit(uint64_t host,uint64_t device,uint64_t slots){
    Credits c;c[Resource::host_bytes]=host;c[Resource::device_bytes]=device;
    c[Resource::task_slots]=slots;c[Resource::event_slots]=slots;return c;
}
int main(){try{
    CreditLedger l(credit(64,256,4)),foreign(credit(64,256,4));
    auto p=l.operation(1),q=l.operation(2),f=foreign.operation(1);
    VersionLifetime a({1,1,1},p),b({1,2,1},q),c({1,3,1},l.operation(3)),other({2,1,1},f);
    VersionLifetime impostor(a.id(),p);
    auto w=credit(16,128,1),r=credit(16,0,1);
    rejects([&]{TestEvent e(p);}); // no admission, no event
    auto x=l.admit_retained(w,w,r,a),y=l.admit_retained(w,w,r,b);
    auto z=foreign.admit_retained(w,w,r,other);
    need(x&&y&&z&&l.used()==credit(64,256,4),"retained charge");
    const auto full=l.used(),ff=foreign.used();
    TestEvent ev(p),pending(f);need(!ev.proof()&&!pending.proof(),"pending not complete");
    ev.status=EventStatus::complete;const auto dp=*ev.proof();auto dq=done(q);
    rejects([&]{TestEvent duplicate(p);});
    rejects([&]{foreign.complete(*z,dp);});
    rejects([&]{foreign.complete(*x,dp);});
    rejects([&]{other.publish(dp);});
    rejects([&]{foreign.quarantine(*x);});
    need(foreign.used()==ff&&foreign.live()==1&&!other.available()&&!pending.proof(),"foreign proof/ticket rejected, pending unchanged");
    rejects([&]{foreign.admit(w,p);});
    need(!l.admit(credit(0,0,1),l.operation(7))&&l.used()==full,"ordinary cannot consume release");
    need(!l.admit_retained(w,w,r,c)&&l.used()==full,"atomic admission");
    auto ca=l.operation(11),cb=l.operation(12),fc=foreign.operation(11);
    rejects([&]{l.begin_release(*x,a,ca);});
    rejects([&]{l.complete(*x,dq);});
    l.complete(*x,dp);l.complete(*y,dq);
    rejects([&]{a.publish(dq);});a.publish(dp);b.publish(dq);
    rejects([&]{a.acquire(fc);});rejects([&]{a.acquire(q);});a.acquire(ca);b.acquire(cb);
    rejects([&]{l.begin_release(*x,b,ca);});
    impostor.publish(dp);
    rejects([&]{l.begin_release(*x,impostor,ca);});
    rejects([&]{l.begin_release(*x,a,fc);});
    l.begin_release(*x,a,ca);l.begin_release(*y,b,cb);
    auto da=done(ca),db=done(cb);
    auto ft=foreign.admit(credit(1,0,1),fc);need(bool(ft),"foreign reader operation");auto df=done(fc);
    rejects([&]{l.finish_release(*x,da,a);});
    a.seal();a.commit();
    rejects([&]{a.acquire(l.operation(13));});rejects([&]{a.release(ca,db);});
    rejects([&]{a.release(ca,df);});
    rejects([&]{a.release(fc,df);});
    rejects([&]{l.finish_release(*x,df,a);});
    rejects([&]{l.finish_release(*x,da,a);});
    a.release(ca,da);rejects([&]{l.finish_release(*x,db,a);});
    rejects([&]{l.finish_release(*x,df,a);});
    l.finish_release(*x,da,a);
    need(l.used()==credit(32,128,2)&&l.live()==1,"exact credit release");
    rejects([&]{l.complete(*x,dp);});
    b.release(cb,db);b.seal();rejects([&]{l.finish_release(*y,db,b);});
    b.commit();l.finish_release(*y,db,b);need(l.used()==Credits{}&&l.live()==0,"all released");
    // Reuse a local numeric label with a fresh identity; old proofs,
    // tickets and admitted operation objects cannot retire the new work.
    rejects([&]{l.admit(w,p);});
    auto fresh=l.operation(1);VersionLifetime later({1,4,2},fresh);auto t=l.admit(credit(1,1,1),fresh);need(bool(t),"fresh label admission");
    TestEvent fresh_pending(fresh);auto held=l.used();
    rejects([&]{l.complete(*t,dp);});rejects([&]{l.complete(*x,dp);});
    rejects([&]{later.publish(dp);});rejects([&]{VersionLifetime stale({1,5,1},p);});
    need(l.used()==held&&!later.available()&&!fresh_pending.proof(),"stale proof unchanged");
    fresh_pending.status=EventStatus::failed;need(!fresh_pending.proof(),"failed not complete");l.quarantine(*t);
    rejects([&]{l.complete(*t,dp);});need(l.live()==1,"quarantine retains charge");
    CreditLedger ql(credit(32,128,2));auto qp=ql.operation(30);VersionLifetime qv({1,4,1},qp);
    auto qt=ql.admit_retained(w,w,r,qv);need(bool(qt),"quarantine retained");auto qd=done(qp);ql.complete(*qt,qd);qv.publish(qd);ql.quarantine(*qt);
    need(!qv.available()&&ql.live()==1,"quarantine version and charge");rejects([&]{qv.acquire(ql.operation(31));});
    Credits limit=credit(128,0,2);limit[Resource::cpu_lanes]=1;
    CreditLedger phased(limit);auto pp=phased.operation(40);VersionLifetime pv({1,5,1},pp);
    auto producer=credit(96,0,1),keep=credit(16,0,0),release=credit(16,0,1);
    producer[Resource::cpu_lanes]=release[Resource::cpu_lanes]=1;
    auto ph=phased.admit_retained(producer,keep,release,pv);
    need(bool(ph)&&phased.used()[Resource::cpu_lanes]==1&&phased.used()[Resource::host_bytes]==96,"same CPU sequential stage");
    auto pd=done(pp);phased.complete(*ph,pd);pv.publish(pd);
    need(phased.used()[Resource::host_bytes]==32&&phased.used()[Resource::cpu_lanes]==1,"transient memory returned");
    need(!phased.admit(producer,phased.operation(41)),"reserved release lane protected");
    auto pr=phased.operation(42);pv.acquire(pr);pv.seal();phased.begin_release(*ph,pv,pr);auto rd=done(pr);pv.release(pr,rd);pv.commit();
    phased.finish_release(*ph,rd,pv);need(phased.used()==Credits{},"phase retirement");
    CreditLedger max(credit(std::numeric_limits<uint64_t>::max(),0,2));
    auto huge=max.admit(credit(std::numeric_limits<uint64_t>::max(),0,1),max.operation(1));need(bool(huge),"max admit");
    const auto saved=max.used();need(!max.admit(credit(1,0,1),max.operation(2))&&max.used()==saved,"overflow safe");
    auto bad=credit(0,0,1);bad[Resource::pinned_bytes]=1;
    rejects([&]{max.admit(bad,max.operation(3));});need(max.used()==saved,"invalid credits atomic");
    // Complete the actual pending foreign producer with its own identity.
    pending.status=EventStatus::complete;auto zd=*pending.proof();foreign.complete(*z,zd);other.publish(zd);
    auto fr=foreign.operation(13);other.acquire(fr);other.seal();foreign.begin_release(*z,other,fr);
    auto fd=done(fr);other.release(fr,fd);other.commit();foreign.finish_release(*z,fd,other);
    foreign.complete(*ft,df);need(!foreign.live()&&foreign.used()==Credits{},"foreign own proof positive");
    std::cout<<"foreign/stale proof, ticket, reader and release rejection; phase positive PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}

#include "hetero/group_legality.hpp"
#include "hetero/cpu_provider.hpp"
#include <array>
#include <atomic>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {
void need(bool ok,const char* m){if(!ok)throw std::runtime_error(m);}
template<class F> void reject(F f){bool denied=false;try{f();}catch(const std::logic_error&){denied=true;}need(denied,"expected rejection");}
CompletionProof done(CompletionEvent& e){need(e.quiesce(),"quiescence");auto p=e.proof();need(bool(p),"actual proof");return *p;}
struct Unblock {std::atomic<bool>& gate;~Unblock(){gate.store(true);gate.notify_all();}};
}
int main(){
    auto host=discover_host(100);HostPolicy policy{};policy.reserve_bytes=8ULL*1024*1024*1024;
    policy.ceilings[Resource::host_bytes]=64*1024*1024;
    policy.ceilings[Resource::cpu_lanes]=2;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=4;
    auto p=admit_host(host,policy);need(p.cpu_ids.size()==2,"admitted workers");
    std::atomic<bool> gate=false;
    uint64_t storage=0,seen1=0,seen2=0;
    CpuProvider provider(p,{4,64,4},{{1,[&](int,std::span<const DataAccess>,std::span<const std::byte>){storage=42;}},
        {2,[&](int,std::span<const DataAccess>,std::span<const std::byte>){seen1=storage;}},
        {3,[&](int,std::span<const DataAccess>,std::span<const std::byte>){gate.wait(false);seen2=storage;}},
        {4,[&](int,std::span<const DataAccess>,std::span<const std::byte>){storage=99;}}});
    CreditLedger ledger(p.admitted);
    Credits work{},keep{},release{};
    work[Resource::cpu_lanes]=work[Resource::task_slots]=work[Resource::event_slots]=1;
    work[Resource::host_bytes]=16;keep[Resource::host_bytes]=8;
    release=work;release[Resource::host_bytes]=8;
    auto expected=group_charge({work,keep,release},p.admitted);
    need(bool(expected),"legal envelope");
    auto producer=ledger.operation(1);
    DataVersion id{1,1,1};VersionLifetime lifetime(id,producer);
    auto ticket=ledger.admit_retained(work,keep,release,lifetime);
    need(ticket&&ledger.used()==*expected,"matches original ledger charge");
    std::array<DataAccess,1> writes{{{id,0,8,true}}},reads{{{id,0,8,false}}};
    auto ep=provider.submit({1,producer,writes,{}});auto dp=done(*ep);
    ledger.complete(*ticket,dp);lifetime.publish(dp);
    auto r1=ledger.operation(2),r2=ledger.operation(3);
    lifetime.acquire(r1);lifetime.acquire(r2);lifetime.seal();lifetime.commit();
    auto t1=ledger.admit(work,r1);need(bool(t1),"first reader");
    auto e1=provider.submit({2,r1,reads,{}});auto d1=done(*e1);
    lifetime.release(r1,d1);ledger.complete(*t1,d1);
    need(seen1==42&&!lifetime.can_retire(),"second reader still live");
    ledger.begin_release(*ticket,lifetime,r2);
    auto e2=provider.submit({3,r2,reads,{}});
    Unblock unblock{gate}; // must run before event destructor on exception
    need(!e2->proof(),"pending event is not proof");
    reject([&]{lifetime.release(r2,d1);});
    reject([&]{ledger.finish_release(*ticket,d1,lifetime);});
    reject([&]{lifetime.retire();});
    need(storage==42&&!lifetime.can_retire(),"no premature slot reuse");
    gate.store(true);gate.notify_all();
    auto d2=done(*e2);need(seen2==42,"actual last reader");
    lifetime.release(r2,d2);
    need(lifetime.can_retire(),"all readers complete");
    ledger.finish_release(*ticket,d2,lifetime);
    need(ledger.used()==Credits{}&&!ledger.live()&&!lifetime.available(),"terminal retirement");
    // Reuse same logical producer label, same physical backing, NEW version
    // and operation. Old proof cannot authorize the new write completion.
    auto next=ledger.operation(1);VersionLifetime later({1,1,2},next);
    auto nt=ledger.admit(work,next);need(bool(nt),"new writer");
    reject([&]{ledger.complete(*nt,dp);});
    reject([&]{later.publish(dp);});
    writes[0].data=later.id();
    auto en=provider.submit({4,next,writes,{}});auto dn=done(*en);
    ledger.complete(*nt,dn);later.publish(dn);later.seal();later.commit();later.retire();
    auto s=provider.stats();
    need(storage==99&&s.submitted==4&&s.completed==4&&!s.failed&&ledger.used()==Credits{},"actual reuse");
    need(swap_quiet(host,discover_host(101)),"swap quiet");
    std::cout<<"actual CPU operations=4 proofs=4 readers=2 stale/pending release denied, backing 42->99, terminal zero\n";
}

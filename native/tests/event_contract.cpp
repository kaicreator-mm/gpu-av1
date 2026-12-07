#include "gav1/continuous.hpp"
#include "gav1/residency.hpp"
#include "host_event.hpp"
#include <atomic>
#include <chrono>
#include <stdexcept>
#include <thread>
using namespace gav1;
using test_transport::Event;
using test_transport::Service;
void need(bool b){if(!b)throw std::runtime_error("event contract");}
template<class F>void reject(F f){bool ok=false;try{f();}catch(const std::exception&){ok=true;}need(ok);}
struct Partial final:ExternalEvent {
    bool started{},retired{};
    void start() override{started=true;throw std::runtime_error("partial submit");}
    bool ready() override{return false;}
    void retire() noexcept override{retired=true;}
};
int main(){
    Service service;Continuous s(1,5,50);Residency r(2,{16,16,0});
    auto host=r.reserve({1,1,1,1},Location::host,16,1);
    auto staging=r.reserve({1,1,1,1},Location::pinned,16,2);r.publish(host,1);
    std::atomic<bool> cpu_release=false,transfer_done=false,cpu_done=false;
    bool transfer_committed=false,consumer_started=false;std::vector<int> commit;
    uint64_t a=0,b=0,c=0,d=0,e=0;
    need(s.submit({{},10,[&]{while(!cpu_release)std::this_thread::yield();cpu_done=true;},[&]{commit.push_back(1);}},a));
    r.begin_read(host,2);
    auto transfer=std::make_shared<Event>(service,[&]{transfer_done=true;});
    need(s.submit({{},10,{},[&]{need(transfer_done);transfer_committed=true;commit.push_back(2);},transfer,
        [&]{need(transfer_done&&!cpu_done);r.publish(staging,2);r.end_read(host,2);}},b));
    // Transfer publishes before ordered codec commit, allowing the next
    // provider to consume its replica while the earlier CPU ticket waits.
    auto next=std::make_shared<Event>(service,[&]{need(transfer_done);},
        [&]{need(!cpu_done&&!transfer_committed);r.begin_read(staging,3);consumer_started=true;});
    need(s.submit({{{b,ReadyAfter::computed}},10,{},[&]{commit.push_back(3);},next,
        [&]{r.end_read(staging,3);cpu_release=true;}},c));
    need(s.submit({{{b,ReadyAfter::committed}},10,[&]{need(transfer_committed);},[&]{commit.push_back(4);}},d));
    reject([&]{s.submit({{},10,{},[]{},transfer},e);});
    reject([&]{s.submit({{},10,[]{},[]{},next},e);});
    reject([&]{r.begin_read(staging,5);});
    s.drain();need(cpu_done&&transfer_done&&transfer_committed&&consumer_started);
    need(commit==std::vector<int>({1,2,3,4}));
    auto stats=s.stats();need(stats.committed==4&&stats.external_started==2&&stats.external_completed==2&&stats.external_polls>=2);
    need(transfer->retire_count==1&&next->retire_count==1);
    r.begin_read(staging,5);r.end_read(staging,5);r.retire(staging);r.retire(host);need(r.live()==0);
    {
        Continuous failed(1,2,20);auto p=std::make_shared<Partial>();bool published=false;uint64_t t=0;
        need(failed.submit({{},10,{},[&]{published=true;},p},t));reject([&]{failed.drain();});
        need(p->started&&p->retired&&failed.poisoned()&&!published);
    }
    {
        Continuous failed(1,2,20);auto p=std::make_shared<Event>(service,[]{throw std::runtime_error("event fault");});
        bool published=false;uint64_t t=0;need(failed.submit({{},10,{},[&]{published=true;},p},t));
        reject([&]{failed.drain();});need(failed.poisoned()&&!published&&p->retire_count==1);
    }
    {
        Continuous failed(1,2,20);auto p=std::make_shared<Event>(service,[]{});
        bool published=false;uint64_t t=0;need(failed.submit({{},10,{},[&]{published=true;},p,
            []{throw std::runtime_error("publication fault");}},t));
        reject([&]{failed.drain();});need(failed.poisoned()&&!published&&p->retire_count==1);
    }
    {
        Continuous cancelled(1,2,20);std::atomic<bool> release=false;bool published=false;uint64_t t=0;
        auto p=std::make_shared<Event>(service,[&]{while(!release)std::this_thread::yield();});
        need(cancelled.submit({{},10,{},[&]{published=true;},p},t));
        need(!cancelled.progress(false));release=true;cancelled.cancel();
        need(p->retire_count==1&&!published&&cancelled.poisoned());
    }
    {
        std::atomic<bool> release=false;bool published=false;uint64_t t=0;
        auto p=std::make_shared<Event>(service,[&]{while(!release)std::this_thread::yield();});
        {Continuous abandoned(1,2,20);need(abandoned.submit({{},10,{},[&]{published=true;},p},t));
         need(!abandoned.progress(false));release=true;}
        need(p->retire_count==1&&!published);
    }
}

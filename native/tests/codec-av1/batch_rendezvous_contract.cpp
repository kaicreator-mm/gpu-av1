#include "batch_rendezvous.hpp"
#include <atomic>
#include <barrier>
#include <iostream>
#include <thread>
#include <array>
using namespace hetero;
void need(bool x){if(!x)throw std::runtime_error("contract");}
struct Job {unsigned id{};};
int main(){
 using namespace std::chrono_literals;
 BatchRendezvous<int,Job> r(4,40,10000us);
 std::array<std::atomic<unsigned>,160> seen{};std::atomic<unsigned> groups{};
 std::barrier start(4);std::array<std::jthread,4> workers;
 for(unsigned k=0;k<4;++k)workers[k]=std::jthread([&,k]{for(unsigned i=0;i<40;++i){start.arrive_and_wait();auto out=r.submit(1,{4*i+k},10,[&](int key,std::span<const Job> jobs){need(key==1);++groups;for(auto x:jobs)++seen[x.id];return BatchOutcome{true,true,4,88*jobs.size()};});need(out.success&&out.quiescent);}});
 for(auto& t:workers){t.join();}
 auto s=r.stats();need(s.requests==160&&s.units==1600&&s.groups==groups&&s.merged_groups>0&&s.peak_jobs<=4&&s.launches==4*s.groups);for(auto& v:seen)need(v==1);
 BatchRendezvous<int,Job> solo(4,40,100us);auto q=solo.submit(0,{0},1,[](int,std::span<const Job> j){need(j.size()==1);return BatchOutcome{true,true,1,8};});need(q.success&&solo.stats().groups==1);
 BatchRendezvous<int,Job> mixed(4,40,10000us);std::barrier pair(2);std::atomic<unsigned> distinct{};
 std::jthread a([&]{pair.arrive_and_wait();need(mixed.submit(1,{1},1,[&](int key,std::span<const Job> j){need(j.size()==1&&key==int(j[0].id));++distinct;return BatchOutcome{true,true,1,0};}).success);});
 std::jthread b([&]{pair.arrive_and_wait();need(mixed.submit(2,{2},1,[&](int key,std::span<const Job> j){need(j.size()==1&&key==int(j[0].id));++distinct;return BatchOutcome{true,true,1,0};}).success);});a.join();b.join();need(distinct==2);
 BatchRendezvous<int,Job> fail(2,20,10000us);std::barrier go(2);std::atomic<unsigned> rejected{};
 auto bad=[&]{go.arrive_and_wait();auto v=fail.submit(1,{0},10,[](int,std::span<const Job>){return BatchOutcome{false,true,0,0};});need(!v.success&&v.quiescent);++rejected;};std::jthread f1(bad),f2(bad);f1.join();f2.join();need(rejected==2&&fail.stats().failed&&!fail.stats().unsafe);
 auto v=fail.submit(1,{0},1,[](int,std::span<const Job>){throw std::logic_error("must not launch");return BatchOutcome{};});need(!v.success&&v.quiescent);
 BatchRendezvous<int,Job> unsafe(1,1,0us);v=unsafe.submit(1,{0},1,[](int,std::span<const Job>)->BatchOutcome{throw std::runtime_error("fault");});need(!v.success&&!v.quiescent&&unsafe.stats().unsafe);
 bool invalid=false;try{solo.submit(0,{0},41,[](int,std::span<const Job>){return BatchOutcome{};});}catch(const std::invalid_argument&){invalid=true;}need(invalid);
 std::cout<<"requests=160 groups="<<s.groups<<" merged="<<s.merged_groups<<" peak="<<s.peak_jobs<<" singleton/mixed/failure/unsafe/budget PASS\n";
}

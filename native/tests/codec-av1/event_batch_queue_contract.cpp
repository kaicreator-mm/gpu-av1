#include "event_batch_queue.hpp"
#include <array>
#include <atomic>
#include <barrier>
#include <thread>
#include <iostream>
using namespace hetero;
void need(bool b){if(!b)throw std::runtime_error("contract");}
int main(){
 using Q=EventBatchQueue<int,int>;using namespace std::chrono_literals;
 std::array<bool,2> active{},ready{};std::array<unsigned,8> seen{};unsigned starts=0,drains=0;
 Q q(2,2,20,8,0us,[&](size_t s,int key,std::span<const int> jobs){need(!active[s]);active[s]=true;++starts;for(int j:jobs){need(j/2==key);++seen[j];}return EventBatchLaunch{4,8*jobs.size()};},[&](size_t s){need(active[s]);if(!ready[s])return BatchPoll::pending;active[s]=false;ready[s]=false;return BatchPoll::complete;},[&](size_t s){++drains;active[s]=false;return true;});
 auto a=q.submit(0,0,10),b=q.submit(0,1,10),c=q.submit(1,2,10),d=q.submit(1,3,10),e=q.submit(2,4,10),f=q.submit(2,5,10);
 need(q.poll(a)==BatchPoll::pending&&starts==2&&active[0]&&active[1]);need(q.poll(d)==BatchPoll::pending);
 ready[1]=true;need(q.poll(d)==BatchPoll::complete&&q.poll(c)==BatchPoll::complete&&starts==3&&active[1]);
 need(q.poll(a)==BatchPoll::pending&&q.poll(e)==BatchPoll::pending);
 ready[0]=true;ready[1]=true;need(q.poll(a)==BatchPoll::complete&&q.poll(b)==BatchPoll::complete&&q.poll(e)==BatchPoll::complete&&q.poll(f)==BatchPoll::complete);
 auto s=q.stats();need(s.groups==3&&s.merged==3&&s.peak_inflight==2&&s.completed==6&&s.launches==12&&q.close()&&!drains);for(unsigned i=0;i<6;++i)need(seen[i]==1);
 unsigned calls=0;Q failure(2,1,10,4,0us,[&](size_t,int,std::span<const int>){++calls;return EventBatchLaunch{};},[](size_t s){return s?BatchPoll::failed:BatchPoll::pending;},[](size_t s){return s==0;});
 auto x=failure.submit(0,0,1),y=failure.submit(1,1,1),z=failure.submit(2,2,1);
 need(failure.poll(x)==BatchPoll::pending&&calls==2);need(failure.poll(y)==BatchPoll::failed&&failure.poll(x)==BatchPoll::failed&&failure.poll(z)==BatchPoll::failed);need(failure.cancel(x)&&!failure.cancel(y)&&failure.cancel(z)&&!failure.close()&&failure.stats().unsafe);
 Q cancel(1,2,10,2,10000us,[](size_t,int,std::span<const int>){throw std::runtime_error("unexpected");return EventBatchLaunch{};},[](size_t){return BatchPoll::pending;},[](size_t){return true;});
 auto u=cancel.submit(0,0,1);need(cancel.cancel(u)&&cancel.poll(u)==BatchPoll::failed&&cancel.close());
 Q launch_fail(1,1,10,1,0us,[](size_t,int,std::span<const int>)->EventBatchLaunch{throw std::runtime_error("launch");},[](size_t){return BatchPoll::pending;},[](size_t){return true;});
 auto v=launch_fail.submit(0,0,1);need(launch_fail.poll(v)==BatchPoll::failed&&launch_fail.cancel(v)&&launch_fail.close());
 bool reject=false;try{q.poll(v);}catch(const std::logic_error&){reject=true;}need(reject);
 std::array<unsigned,160> claims{};
 std::array<bool,2> live{};
 std::array<unsigned,2> remaining{};
 Q concurrent(2,4,40,4,100us,[&](size_t slot,int key,std::span<const int> jobs){
  need(!live[slot]);live[slot]=true;remaining[slot]=3;
  for(auto j:jobs){need(j/40==key);++claims[j];}
  return EventBatchLaunch{1,8*jobs.size()};
 },[&](size_t slot){need(live[slot]&&remaining[slot]);if(--remaining[slot])return BatchPoll::pending;live[slot]=false;return BatchPoll::complete;},[&](size_t slot){live[slot]=false;return true;});
 std::barrier gate(4);std::atomic<unsigned> done{};
 std::array<std::jthread,4> workers;
 for(unsigned k=0;k<4;++k)workers[k]=std::jthread([&,k]{
  for(unsigned j=0;j<40;++j){gate.arrive_and_wait();auto ticket=concurrent.submit(k,k*40+j,10);
   auto result=BatchPoll::pending;while(result==BatchPoll::pending){result=concurrent.poll(ticket);std::this_thread::yield();}
   need(result==BatchPoll::complete);++done;
  }
 });
 for(auto& w:workers)w.join();
 auto cs=concurrent.stats();need(done==160&&cs.requests==160&&cs.completed==160&&cs.groups==160&&cs.peak_inflight<=2&&concurrent.close());
 for(auto x:claims)need(x==1);
 std::cout<<"160 concurrent requests exactly once; 3 merged groups, 6 requests, peak 2 in-flight, out-of-order completion, failure drain/quarantine, cancellation, launch failure, foreign ticket PASS\n";
}

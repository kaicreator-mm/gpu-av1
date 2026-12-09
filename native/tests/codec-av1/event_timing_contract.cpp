#include "event_batch_queue.hpp"
#include <array>
#include <barrier>
#include <iostream>
#include <thread>
using namespace hetero;
void need(bool x){if(!x)throw std::runtime_error("timing contract");}
int main(){
 using Q=EventBatchQueue<int,int>;using namespace std::chrono_literals;
 std::array<bool,2> live{},ready{};
 Q q(2,2,20,6,0us,[&](size_t s,int,std::span<const int> jobs){need(!live[s]);live[s]=true;return EventBatchLaunch{1,8*jobs.size()};},[&](size_t s){need(live[s]);if(!ready[s])return BatchPoll::pending;live[s]=false;ready[s]=false;return BatchPoll::complete;},[&](size_t s){live[s]=false;return true;});
 auto a=q.submit(0,0,10),b=q.submit(0,1,10),c=q.submit(1,2,10),d=q.submit(2,3,10);
 need(q.poll(a)==BatchPoll::pending);need(q.poll(d)==BatchPoll::pending);
 auto x=q.stats();need(x.groups==2&&x.sealed_full==1&&x.sealed_pressure==1&&x.sealed_deadline==1&&x.peak_outstanding==4&&x.pending_polls==2&&x.proved_groups==0);
 std::this_thread::sleep_for(2ms);ready[1]=true;need(q.poll(c)==BatchPoll::complete);need(q.poll(d)==BatchPoll::pending);
 ready[0]=true;ready[1]=true;need(q.poll(a)==BatchPoll::complete&&q.poll(b)==BatchPoll::complete&&q.poll(d)==BatchPoll::complete);
 auto s=q.stats();need(s.groups==3&&s.proved_groups==3&&s.completed==4&&s.poll_calls==s.pending_polls+3&&s.slot_wait_ns>=1000000&&s.proof_wait_ns>=1000000&&s.max_queue_ns>=1000000&&q.close());
 Q failure(1,1,1,1,0us,[](size_t,int,std::span<const int>)->EventBatchLaunch{throw std::runtime_error("launch");},[](size_t){return BatchPoll::pending;},[](size_t){return true;});
 auto f=failure.submit(0,0,1);need(failure.poll(f)==BatchPoll::failed&&failure.stats().proved_groups==0&&failure.stats().groups==1&&failure.stats().failed==1&&failure.close());
 Q cancel(1,2,2,2,10000us,[](size_t,int,std::span<const int>){return EventBatchLaunch{};},[](size_t){return BatchPoll::pending;},[](size_t){return true;});
 auto u=cancel.submit(0,0,1);need(cancel.cancel(u)&&cancel.stats().groups==0&&cancel.stats().proved_groups==0&&cancel.stats().sealed_full==0&&cancel.close());
 std::cout<<"3 seal reasons, slot contention, out-of-order proof timing, failure/cancel accounting PASS\n";
}

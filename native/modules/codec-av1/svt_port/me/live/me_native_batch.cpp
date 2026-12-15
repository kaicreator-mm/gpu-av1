#include "me_native_abi.h"
#include <array>
#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <thread>
// Diagnostic CPU-only coalescing of independent, already-ready native owners.
// All callers block until their own result is complete. No retained pixels,
// detached worker, device residency inference or per-call CUDA dispatch.
namespace {
using Clock=std::chrono::steady_clock;
constexpr unsigned max_jobs=64,max_requests=16;
using Ns=std::chrono::nanoseconds;
int direct(const R9HmeV1*j,uint32_t n,R9HmeOutV1*out,int32_t*status){
 for(uint32_t i=0;i<n;++i){status[i]=r9_me_hme_v1(j+i,out+i);if(status[i]<0)return -1;}
 return 0;
}
unsigned wait_us(){
 const char*s=std::getenv("R9_ME_COALESCE_US");
 if(!s||!*s)return 0;
 char*end=nullptr;unsigned long v=std::strtoul(s,&end,10);
 return end&&!*end&&v<=100?unsigned(v):0;
}
struct Request{
 const R9HmeV1* jobs;uint32_t n;R9HmeOutV1*out;int32_t*status;
 Clock::time_point arrival;int rc=-1;bool done=false;
};
struct Queue{
 const unsigned delay=wait_us();
 std::mutex mu;std::condition_variable cv;
 std::array<Request*,max_requests> pending{};unsigned count=0,jobs=0;bool leader=false;
 uint64_t calls=0,groups=0,multi=0,multi_calls=0,total_jobs=0,peak_jobs=0,peak_owners=0,bypass=0,wait_ns=0,service_ns=0,max_wait_ns=0;
 std::array<uint64_t,8> histogram{};
 ~Queue(){
  if(delay)std::fprintf(stderr,"R9_HME_COALESCE target_us=%u calls=%llu groups=%llu multi=%llu multi_calls=%llu jobs=%llu peak_jobs=%llu peak_owners=%llu bypass=%llu wait_ns=%llu max_wait_ns=%llu service_ns=%llu wait_hist=%llu,%llu,%llu,%llu,%llu,%llu,%llu,%llu\n",
   delay,(unsigned long long)calls,(unsigned long long)groups,(unsigned long long)multi,(unsigned long long)multi_calls,(unsigned long long)total_jobs,(unsigned long long)peak_jobs,(unsigned long long)peak_owners,(unsigned long long)bypass,(unsigned long long)wait_ns,(unsigned long long)max_wait_ns,(unsigned long long)service_ns,
   (unsigned long long)histogram[0],(unsigned long long)histogram[1],(unsigned long long)histogram[2],(unsigned long long)histogram[3],(unsigned long long)histogram[4],(unsigned long long)histogram[5],(unsigned long long)histogram[6],(unsigned long long)histogram[7]);
 }
 int run(Request&r){
  if(!delay)return direct(r.jobs,r.n,r.out,r.status);
  std::unique_lock lock(mu);++calls;
  // Bounded queue. While a leader computes, new arrivals use direct CPU
  // instead of waiting behind an unrelated compute wave.
  if(leader||count==max_requests||jobs+r.n>max_jobs){++bypass;lock.unlock();return direct(r.jobs,r.n,r.out,r.status);}
  pending[count++]=&r;jobs+=r.n;cv.notify_all();
  // First owner is elected collector, not a dedicated thread.
  if(count!=1){cv.wait(lock,[&]{return r.done;});return r.rc;}
  auto deadline=r.arrival+std::chrono::microseconds(delay);
  cv.wait_until(lock,deadline,[&]{return count==max_requests||jobs>=max_jobs;});
  leader=true;
  std::array<Request*,max_requests> batch=pending;unsigned n=count,m=jobs;count=jobs=0;
  auto start=Clock::now();++groups;total_jobs+=m;peak_jobs=std::max<uint64_t>(peak_jobs,m);peak_owners=std::max<uint64_t>(peak_owners,n);
  if(n>1){++multi;multi_calls+=n;}
  for(unsigned i=0;i<n;++i){
   auto v=uint64_t(std::chrono::duration_cast<Ns>(start-batch[i]->arrival).count());wait_ns+=v;max_wait_ns=std::max(max_wait_ns,v);
   unsigned b=v<5000?0:v<10000?1:v<20000?2:v<50000?3:v<100000?4:v<200000?5:v<1000000?6:7;++histogram[b];
  }
  lock.unlock();
  // This experiment measures the owner rendezvous, not a faster CPU
  // algorithm. The eventual GPU backend must additionally group by
  // versioned arena identity and measured profitability.
  for(unsigned i=0;i<n;++i){auto*q=batch[i];q->rc=direct(q->jobs,q->n,q->out,q->status);}
  auto end=Clock::now();lock.lock();service_ns+=uint64_t(std::chrono::duration_cast<Ns>(end-start).count());
  for(unsigned i=0;i<n;++i)batch[i]->done=true;
  leader=false;cv.notify_all();return r.rc;
 }
};
Queue& queue(){static Queue q;return q;}
}
extern "C" int r9_me_hme_batch_v1(const R9HmeV1*jobs,uint32_t n,R9HmeOutV1*out,int32_t*status){
 if(!jobs||!out||!status||!n||n>16)return -1;
 Request r{jobs,n,out,status,Clock::now()};return queue().run(r);
}

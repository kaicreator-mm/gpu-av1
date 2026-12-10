#pragma once
#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <mutex>
#include <span>
#include <stdexcept>
#include <vector>
namespace hetero {
struct BatchOutcome {bool success{},quiescent{};uint64_t launches{},descriptor_bytes{};};
struct RendezvousStats {uint64_t groups{},requests{},units{},merged_groups{},peak_jobs{},launches{},descriptor_bytes{},failed_groups{};bool failed{},unsafe{};};
// Bounded synchronous rendezvous. The first caller leads on its own thread;
// followers retain their admitted backing until the leader's terminal proof.
// Only compatible keys coalesce; a timeout/pressure flush permits singletons.
// Execute must return quiescent only after actual device proof or safe drain.
template<class Key,class Job> class BatchRendezvous {
 using Clock=std::chrono::steady_clock;
 struct Group {Key key;std::vector<Job> jobs;size_t units{};bool sealed{},done{};BatchOutcome outcome{};};
 const size_t max_jobs_,max_units_;const std::chrono::microseconds wait_;
 mutable std::mutex mutex_;std::condition_variable cv_;
 std::shared_ptr<Group> current_;RendezvousStats stats_;
public:
 BatchRendezvous(size_t jobs,size_t units,std::chrono::microseconds wait):max_jobs_(jobs),max_units_(units),wait_(wait){
  if(!jobs||jobs>16||!units||units>2240||wait.count()<0||wait.count()>10000)throw std::invalid_argument("rendezvous limits");
 }
 BatchRendezvous(const BatchRendezvous&)=delete;BatchRendezvous& operator=(const BatchRendezvous&)=delete;
 template<class Execute> BatchOutcome submit(Key key,Job job,size_t units,Execute execute){
  if(!units||units>max_units_)throw std::invalid_argument("rendezvous units");
  std::unique_lock lock(mutex_);std::shared_ptr<Group> group;bool leader=false;
  for(;;){
   if(stats_.failed)return {false,!stats_.unsafe,0,0};
   if(!current_){
    group=std::make_shared<Group>();group->key=key;group->jobs.reserve(max_jobs_);group->jobs.push_back(std::move(job));group->units=units;current_=group;leader=true;break;
   }
   if(!current_->sealed&&current_->key==key&&current_->jobs.size()<max_jobs_&&units<=max_units_-current_->units){
    group=current_;group->jobs.push_back(std::move(job));group->units+=units;break;
   }
   // A different route or full unit budget requests an immediate flush.
   current_->sealed=true;cv_.notify_all();cv_.wait(lock,[&]{return stats_.failed||!current_;});
  }
  if(group->jobs.size()==max_jobs_||group->units==max_units_)group->sealed=true;
  cv_.notify_all();
  if(!leader){cv_.wait(lock,[&]{return group->done;});return group->outcome;}
  cv_.wait_until(lock,Clock::now()+wait_,[&]{return group->sealed;});group->sealed=true;
  lock.unlock();BatchOutcome result{};
  try{result=execute(key,std::span<const Job>(group->jobs));}catch(...){result={false,false,0,0};}
  if(!result.quiescent)result.success=false;
  lock.lock();group->outcome=result;group->done=true;
  ++stats_.groups;stats_.requests+=group->jobs.size();stats_.units+=group->units;stats_.merged_groups+=group->jobs.size()>1;
  stats_.peak_jobs=std::max(stats_.peak_jobs,uint64_t(group->jobs.size()));stats_.launches+=result.launches;stats_.descriptor_bytes+=result.descriptor_bytes;
  if(!result.success){++stats_.failed_groups;stats_.failed=true;stats_.unsafe=!result.quiescent;}
  current_.reset();cv_.notify_all();return result;
 }
 RendezvousStats stats()const{std::lock_guard lock(mutex_);return stats_;}
};
}

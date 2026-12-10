#pragma once
#include <algorithm>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <mutex>
#include <span>
#include <stdexcept>
#include <vector>
namespace hetero {
enum class BatchPoll {pending,complete,failed};
struct EventBatchStats {
 uint64_t requests{},groups{},merged{},units{},peak_inflight{},peak_jobs{},completed{},failed{},launches{},descriptor_bytes{};bool unsafe{};
 // Group-weighted host-observed timings, not CUDA hardware duration.
 uint64_t collect_ns{},slot_wait_ns{},submit_ns{},proof_wait_ns{},max_queue_ns{},poll_calls{},pending_polls{},peak_outstanding{},sealed_full{},sealed_pressure{},sealed_deadline{},proved_groups{};
};
struct EventBatchLaunch {uint64_t launches{},descriptor_bytes{};};
// Provider callbacks run on a caller with the shared device context current.
// The queue owns neither input nor output. All members retain backing until
// their ticket is terminal or cancel() has certified a drain.
// One physical slot per in-flight group; a slot is not reused before proof.
template<class Key,class Job> class EventBatchQueue {
 using Clock=std::chrono::steady_clock;
 enum class State {collecting,sealed,active,complete,failed};
 enum class Seal {full,pressure,deadline};
 struct Group {Key key;std::vector<Job> jobs;size_t units{},slot{};Clock::time_point created,deadline,sealed,submitted;State state=State::collecting;bool safe=true;};
public:
 class Ticket {
  friend class EventBatchQueue;
  std::shared_ptr<Group> group_;
  const EventBatchQueue* owner_{};
  Ticket(std::shared_ptr<Group> g,const EventBatchQueue* o):group_(std::move(g)),owner_(o){}
 public: Ticket()=default;
 };
 using Launch=std::function<EventBatchLaunch(size_t,const Key&,std::span<const Job>)>;
 using Poll=std::function<BatchPoll(size_t)>;
 using Drain=std::function<bool(size_t)>;
private:
 const size_t slots_,max_jobs_,max_units_,max_requests_;
 const std::chrono::microseconds wait_;
 Launch launch_;Poll poll_;Drain drain_;
 mutable std::mutex mutex_;
 std::vector<std::shared_ptr<Group>> groups_;
 std::vector<bool> busy_;
 size_t outstanding_{},inflight_{};
 bool stopped_{};
 EventBatchStats stats_;
 static uint64_t elapsed(Clock::time_point a,Clock::time_point b){return std::chrono::duration_cast<std::chrono::nanoseconds>(b-a).count();}
 void seal(Group& g,Seal reason){
  if(g.state!=State::collecting)throw std::logic_error("group seal state");
  g.sealed=Clock::now();g.state=State::sealed;
  if(reason==Seal::full)++stats_.sealed_full;
  else if(reason==Seal::pressure)++stats_.sealed_pressure;
  else ++stats_.sealed_deadline;
 }
 bool terminal(const Group& g)const{return g.state==State::complete||g.state==State::failed;}
 void end(Group& g,bool success,bool safe){
  if(g.state==State::active){if(safe)busy_[g.slot]=false;--inflight_;}
  outstanding_-=g.jobs.size();g.safe=safe;g.state=success?State::complete:State::failed;
  if(success)stats_.completed+=g.jobs.size();else stats_.failed+=g.jobs.size();
  stats_.unsafe|=!safe;
 }
 bool drain(size_t slot)noexcept{try{return drain_(slot);}catch(...){return false;}}
 void stop_locked(){
  stopped_=true;
  for(auto& p:groups_)if(!terminal(*p)){const bool safe=p->state!=State::active||drain(p->slot);end(*p,false,safe);}
  groups_.clear();
 }
 void progress(){
  if(stopped_)return;
  for(auto& p:groups_)if(p->state==State::active){
   ++stats_.poll_calls;BatchPoll r=BatchPoll::failed;try{r=poll_(p->slot);}catch(...){}
   if(r==BatchPoll::failed){stop_locked();return;}
   if(r==BatchPoll::pending)++stats_.pending_polls;
   if(r==BatchPoll::complete){stats_.proof_wait_ns+=elapsed(p->submitted,Clock::now());++stats_.proved_groups;end(*p,true,true);}
  }
  const auto now=Clock::now();
  for(auto& p:groups_){
   if(p->state==State::collecting&&now>=p->deadline)seal(*p,Seal::deadline);
   if(p->state!=State::sealed)continue;
   auto it=std::find(busy_.begin(),busy_.end(),false);if(it==busy_.end())break;
   p->slot=size_t(it-busy_.begin());*it=true;p->state=State::active;++inflight_;
   stats_.peak_inflight=std::max(stats_.peak_inflight,uint64_t(inflight_));
   ++stats_.groups;stats_.merged+=p->jobs.size()>1;stats_.peak_jobs=std::max(stats_.peak_jobs,uint64_t(p->jobs.size()));
   const auto start=Clock::now();
   stats_.collect_ns+=elapsed(p->created,p->sealed);stats_.slot_wait_ns+=elapsed(p->sealed,start);stats_.max_queue_ns=std::max(stats_.max_queue_ns,elapsed(p->created,start));
   try{auto x=launch_(p->slot,p->key,p->jobs);p->submitted=Clock::now();stats_.submit_ns+=elapsed(start,p->submitted);stats_.launches+=x.launches;stats_.descriptor_bytes+=x.descriptor_bytes;}
   catch(...){stop_locked();return;}
  }
  std::erase_if(groups_,[&](const auto& p){return terminal(*p);});
 }
 void validate(const Ticket& t)const{if(t.owner_!=this||!t.group_)throw std::logic_error("batch ticket scope");}
public:
 EventBatchQueue(size_t slots,size_t jobs,size_t units,size_t requests,std::chrono::microseconds wait,Launch launch,Poll poll,Drain drain)
 :slots_(slots),max_jobs_(jobs),max_units_(units),max_requests_(requests),wait_(wait),launch_(std::move(launch)),poll_(std::move(poll)),drain_(std::move(drain)){
  if(!slots_||slots_>16||!jobs||jobs>16||!units||units>2240||requests<jobs||requests>64||wait.count()<0||wait.count()>10000||!launch_||!poll_||!drain_)throw std::invalid_argument("event batch bounds");
  busy_.resize(slots_);groups_.reserve(requests);
 }
 Ticket submit(Key key,Job job,size_t units){
  std::lock_guard lock(mutex_);
  if(stopped_||!units||units>max_units_||outstanding_>=max_requests_)throw std::runtime_error("event batch admission");
  std::shared_ptr<Group> group;
  for(auto& p:groups_)if(p->state==State::collecting){
   if(p->key==key&&p->jobs.size()<max_jobs_&&units<=max_units_-p->units){group=p;break;}
   seal(*p,Seal::pressure);
  }
  if(!group){group=std::make_shared<Group>();group->key=key;group->created=Clock::now();group->deadline=group->created+wait_;group->jobs.reserve(max_jobs_);groups_.push_back(group);}
  group->jobs.push_back(std::move(job));group->units+=units;++outstanding_;++stats_.requests;stats_.units+=units;
  stats_.peak_outstanding=std::max(stats_.peak_outstanding,uint64_t(outstanding_));
  if(group->jobs.size()==max_jobs_||group->units==max_units_)seal(*group,Seal::full);
  return Ticket(group,this);
 }
 BatchPoll poll(const Ticket& t){std::lock_guard lock(mutex_);validate(t);progress();if(t.group_->state==State::complete)return BatchPoll::complete;if(t.group_->state==State::failed)return BatchPoll::failed;return BatchPoll::pending;}
 bool cancel(const Ticket& t){std::lock_guard lock(mutex_);validate(t);if(!terminal(*t.group_))stop_locked();return t.group_->safe;}
 bool close(){std::lock_guard lock(mutex_);if(outstanding_)stop_locked();stopped_=true;return !stats_.unsafe&&!outstanding_&&!inflight_;}
 EventBatchStats stats()const{std::lock_guard lock(mutex_);return stats_;}
};
}

#pragma once
// R9 mixed resident motion-search wave. Native owner certifies readiness
// and exact arena versions. No implicit batching across native barriers.
#include "resident_ready_hme.hpp"
#include <variant>
namespace r9svt {
struct ReadyFullpelBatch {
 hetero::Id id;FrameRead src,ref;
 std::shared_ptr<FullpelProvider<>> provider;
 std::vector<r9full::Search> jobs;
 std::vector<r9full::Best> initial;
 std::function<void(std::span<const r9full::Best>)> consume;
};
using ReadyMeBatch=std::variant<ReadyHmeBatch,ReadyFullpelBatch>;
inline hetero::MixedStats run_ready_me(std::shared_ptr<ResidentFrames> frames,hetero::CreditLedger& ledger,
 std::span<const ReadyMeBatch> batches,bool serialized=false,std::span<const hetero::MixedWork> independent={}){
 if(!frames||(batches.empty()&&independent.empty())||batches.size()+independent.size()>8)throw std::logic_error("ME wave bounds");
 struct State{const ReadyMeBatch* batch;std::optional<hetero::MixedWork> inner;bool released=false;};
 std::vector<std::shared_ptr<State>> states;std::vector<hetero::MixedWork> work;std::set<const void*> lanes;
 std::map<hetero::Id,std::shared_ptr<State>> by_id;
 for(auto& item:batches)std::visit([&](const auto&b){
  using B=std::decay_t<decltype(b)>;
  if(!b.id||b.id>=UINT64_MAX/2||!b.src.epoch||!b.ref.epoch||!b.provider||!b.provider->idle()||b.jobs.empty()||b.jobs.size()>256||!b.consume||
     !lanes.insert(b.provider.get()).second||by_id.contains(b.id))throw std::logic_error("ME batch contract");
  if constexpr(std::is_same_v<B,ReadyHmeBatch>){
   if(b.route!=HmeRoute::small_gpu&&b.route!=HmeRoute::large_gpu)throw std::logic_error("HME route");
  }else if(b.initial.size()!=b.jobs.size()*85)throw std::logic_error("Fullpel prior extent");
  auto s=std::make_shared<State>(State{&item,{},false});states.push_back(s);by_id.emplace(b.id,s);
  hetero::Credits c{};c[hetero::Resource::task_slots]=c[hetero::Resource::event_slots]=1;
  work.push_back({b.id,c,{},{},{},[s]{return std::visit([](const auto&x){return x.provider->idle();},*s->batch);},
   [s,frames](const hetero::Operation&op){
    std::visit([&](const auto&x){
     using X=std::decay_t<decltype(x)>;
     auto src=frames->acquire_reader(x.src.slot,x.src.epoch,op);
     auto ref=x.src==x.ref?src:frames->acquire_reader(x.ref.slot,x.ref.epoch,op);
     if constexpr(std::is_same_v<X,ReadyHmeBatch>)
      s->inner=x.provider->prepare(x.id,{src.binding,src.device},{ref.binding,ref.device},x.jobs,x.route,x.consume);
     else s->inner=x.provider->prepare(x.id,{src.binding,src.device},{ref.binding,ref.device},x.jobs,x.initial,x.consume);
    },*s->batch);
    return s->inner->launch(op);
   },{},[s]{if(!s->inner)throw std::logic_error("missing ME work");s->inner->finalize();}});
 },item);
 // Additional work must use a distinct precharged lane, no resident
 // reader and no dependency on this ME wave. Caller owns its lifecycle.
 std::set<hetero::Id> extra_ids;
 for(auto& w:independent){
  if(!w.id||by_id.contains(w.id)||!extra_ids.insert(w.id).second)throw std::logic_error("independent wave identity");
  work.push_back(w);
 }
 hetero::MixedQueueOptions q{};q.enabled=true;q.external_ledger=&ledger;
 q.final_proof=[&](hetero::Id id,const hetero::Operation&op,const hetero::CompletionProof&p){
  if(extra_ids.contains(id)){if(!p.matches(op))throw std::logic_error("independent proof");return;}
  auto&s=*by_id.at(id);if(s.released||!p.matches(op))throw std::logic_error("ME reader proof");
  std::visit([&](const auto&b){
   frames->release_reader(b.src.slot,b.src.epoch,op,p);
   if(!(b.src==b.ref))frames->release_reader(b.ref.slot,b.ref.epoch,op,p);
  },*s.batch);s.released=true;s.inner.reset();
 };
 auto stats=hetero::execute_mixed_frontier(ledger.capacity(),work,serialized,q);
 for(auto&s:states)if(!s->released)throw std::logic_error("unreleased ME reader");
 return stats;
}
}

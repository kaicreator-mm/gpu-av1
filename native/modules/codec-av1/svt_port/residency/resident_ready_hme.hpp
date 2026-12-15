#pragma once
// Bounded owner-declared independent HME batches. No inference of native
// readiness; the SVT segment/SB owner supplies compatible already-ready
// descriptors and exact padded arena versions. Existing R8 frontier owns
// admission and event polling, including real operation identity.
#include "typed_device_session.hpp"
namespace r9svt {
struct FrameRead {size_t slot;hetero::Id epoch;bool operator==(const FrameRead&)const=default;};
struct ReadyHmeBatch {
 hetero::Id id;FrameRead src,ref;HmeRoute route;
 std::shared_ptr<HmeProvider<>> provider;
 std::vector<r9me::Search> jobs;
 std::function<void(std::span<const r9me::Result>)> consume;
};
inline hetero::MixedStats run_ready_hme(std::shared_ptr<ResidentFrames> frames,hetero::CreditLedger& ledger,
 std::span<const ReadyHmeBatch> batches,bool serialized=false){
 if(!frames||batches.empty()||batches.size()>8)throw std::logic_error("ready wave bounds");
 struct State{const ReadyHmeBatch* batch;std::optional<hetero::MixedWork> inner;bool released=false;};
 std::vector<std::shared_ptr<State>> states;std::vector<hetero::MixedWork> work;std::set<const void*> lanes;
 std::map<hetero::Id,std::shared_ptr<State>> by_id;
 for(auto&b:batches){
  if(!b.id||b.id>=UINT64_MAX/2||!b.src.epoch||!b.ref.epoch||!b.provider||!b.provider->idle()||b.jobs.empty()||b.jobs.size()>256||!b.consume||
     (b.route!=HmeRoute::small_gpu&&b.route!=HmeRoute::large_gpu)||!lanes.insert(b.provider.get()).second||by_id.contains(b.id))
   throw std::logic_error("ready batch contract");
  auto s=std::make_shared<State>(State{&b,{},false});states.push_back(s);by_id.emplace(b.id,s);
  hetero::Credits c{};c[hetero::Resource::task_slots]=c[hetero::Resource::event_slots]=1;
  work.push_back({b.id,c,{},{},{},[s]{return s->batch->provider->idle();},
   [s,frames](const hetero::Operation& op){
    auto& b=*s->batch;
    auto src=frames->acquire_reader(b.src.slot,b.src.epoch,op);
    auto ref=b.src==b.ref?src:frames->acquire_reader(b.ref.slot,b.ref.epoch,op);
    s->inner=b.provider->prepare(b.id,{src.binding,src.device},{ref.binding,ref.device},b.jobs,b.route,b.consume);
    return s->inner->launch(op);
   },{},[s]{if(!s->inner)throw std::logic_error("missing HME work");s->inner->finalize();}});
 }
 hetero::MixedQueueOptions options{};options.enabled=true;options.external_ledger=&ledger;
 options.final_proof=[&](hetero::Id id,const hetero::Operation&op,const hetero::CompletionProof&p){
  auto&s=*by_id.at(id);if(s.released||!p.matches(op))throw std::logic_error("HME reader proof");
  auto&b=*s.batch;frames->release_reader(b.src.slot,b.src.epoch,op,p);
  if(!(b.src==b.ref))frames->release_reader(b.ref.slot,b.ref.epoch,op,p);
  s.released=true;s.inner.reset();
 };
 // On failure outstanding readers are not released by a fake proof; caller
 // must stop producer and abort/drain whole session, not reuse frames.
 auto stats=hetero::execute_mixed_frontier(ledger.capacity(),work,serialized,options);
 for(auto&s:states)if(!s->released)throw std::logic_error("unreleased HME reader");
 return stats;
}
}

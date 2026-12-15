#include "segment_graph.hpp"
#include "me_contract.hpp"
#include <array>
#include <fstream>
#include <iostream>
#include <vector>
using namespace hetero;
using namespace r9svt;
static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
template<class T>static void read(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"snapshot truncation");}
struct Job{r9me::Search q;std::vector<uint8_t>s,r;r9me::Result expected;};
static std::vector<Job> load(const char*p){
 std::ifstream f(p,std::ios::binary);need(bool(f),"snapshot open");std::vector<Job> jobs;
 while(f.peek()!=EOF){uint64_t id,sad;std::array<uint32_t,17>h;read(f,&id,1);read(f,h.data(),17);read(f,&sad,1);
  need(h[0]==0x4d453931&&h[1]==1&&h[11]<=4194304&&h[12]<=4194304,"snapshot header");
  Job j{{0,0,h[3],h[4],h[5],h[6],h[7],h[8],h[9],h[10],int32_t(h[13]),int32_t(h[14])},std::vector<uint8_t>(h[11]),std::vector<uint8_t>(h[12]),{uint32_t(sad),int32_t(h[15]),int32_t(h[16])}};
  read(f,j.s.data(),j.s.size());read(f,j.r.data(),j.r.size());need(r9me::valid(j.q,j.s.size(),j.r.size()),"search geometry");jobs.push_back(std::move(j));
 }return jobs;
}
struct Event final:CompletionEvent {
 unsigned polls;bool fail;bool&quiet;
 Event(const Operation&o,unsigned p,bool f,bool&q):CompletionEvent(o),polls(p),fail(f),quiet(q){}
 EventStatus poll()override{if(fail)return EventStatus::failed;if(polls){--polls;return EventStatus::pending;}return EventStatus::complete;}
 bool quiesce()noexcept override{quiet=true;return true;}
};
template<class F>static void rejects(F f){bool caught=false;try{f();}catch(const std::logic_error&){caught=true;}need(caught,"expected rejection");}
int main(int argc,char**argv){try{
 need(argc>=2,"snapshot files required");std::vector<Job> jobs;
 for(int i=1;i<argc;i++){auto a=load(argv[i]);jobs.insert(jobs.end(),std::make_move_iterator(a.begin()),std::make_move_iterator(a.end()));}
 need(!jobs.empty(),"empty");Credits caps{},charge{};caps[Resource::task_slots]=8;caps[Resource::event_slots]=8;charge[Resource::task_slots]=charge[Resource::event_slots]=1;
 size_t committed=0,fragments=0;uint64_t edges=0,proofs=0;bool quiet=false;
 for(size_t start=0;start<jobs.size();start+=16){
  size_t n=std::min<size_t>(16,jobs.size()-start);uint64_t extent=1;
  for(size_t i=0;i<n;i++)extent=std::max<uint64_t>(extent,jobs[start+i].r.size());
  std::vector<uint8_t> backing(extent); // real preallocated host reference slot
  SegmentGraph graph(fragments+1,2,4,64);Id session=fragments+1;
  Id task=1;size_t published=0;std::vector<r9me::Result> staged(n);
  for(size_t i=0;i<n;i++){
   FrameBinding b{session,1,i+1,1,1,extent};
   graph.publish(b,{task++,charge,{},{},{},[]{return true;},[&,i](const Operation&o){
    need(published==i,"overwrite before old reader finalize");auto&j=jobs[start+i];std::copy(j.r.begin(),j.r.end(),backing.begin());
    return std::make_unique<Event>(o,1,false,quiet);},{},[&,i]{need(published==i,"publish order");}});
   std::array<FrameBinding,1> in{b};
   graph.compute(in,{task++,charge,{},{},{},[]{return true;},[&,i](const Operation&o){
    auto&j=jobs[start+i];staged[i]=r9me::reference(j.s.data(),backing.data(),j.q);return std::make_unique<Event>(o,2,false,quiet);},{},[&,i]{
    auto a=staged[i],e=jobs[start+i].expected;need(a.sad==e.sad&&a.x==e.x&&a.y==e.y,"native mismatch");need(published==i,"reader order");++published;++committed;
   }});
  }
  auto stats=graph.run(caps);need(stats.completed==2*n&&stats.terminal==Credits{}&&published==n,"terminal credits");edges+=stats.dependency_edges;proofs+=stats.proofs;++fragments;
 }
 // Fault: no dependent submission or finalize; actual R8 event quiescence.
 bool dependent=false,finalized=false;SegmentGraph bad(999,2,4,8);FrameBinding a{999,1,1,1,1,64};
 bad.publish(a,{1,charge,{},{},{},[]{return true;},[&](const Operation&o){return std::make_unique<Event>(o,0,true,quiet);},{},[&]{finalized=true;}});
 std::array<FrameBinding,1> input{a};
 bad.compute(input,{2,charge,{},{},{},[]{return true;},[&](const Operation&o){dependent=true;return std::make_unique<Event>(o,0,false,quiet);},{},{}});
 quiet=false;rejects([&]{bad.run(caps);});need(quiet&&!dependent&&!finalized,"fault isolation");
 rejects([&]{bad.run(caps);});
 SegmentGraph stale(1000,2,4,8);FrameBinding old{1000,1,1,1,1,64},next{1000,1,2,1,1,64};stale.initial(old);
 auto work=[&](Id id){return MixedWork{id,charge,{},{},{},[]{return true;},[&](const Operation&o){return std::make_unique<Event>(o,0,false,quiet);},{},{}};};
 stale.publish(next,work(1));std::array<FrameBinding,1> oldref{old};rejects([&]{stale.compute(oldref,work(2));});rejects([&]{stale.run(caps);});
 SegmentGraph foreign(1001,2,4,8);rejects([&]{foreign.initial(old);});
 std::cout<<"R9_SEGMENT_REAL_HME_EXACT "<<committed<<"/"<<jobs.size()<<" fragments="<<fragments<<" edges="<<edges<<" proofs="<<proofs<<"\nFAULT_DRAIN_STALE_SESSION_SINGLE_USE_POISON_PASS\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

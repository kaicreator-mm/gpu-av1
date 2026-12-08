#include "hetero/mixed_frontier.hpp"
#include <iostream>
using namespace hetero;
void need(bool b){if(!b)throw std::logic_error("future cap contract");}
struct E final:CompletionEvent{
 unsigned n;unsigned& running;
 E(const Operation&o,unsigned count,unsigned&r):CompletionEvent(o),n(count),running(r){++running;}
 ~E(){--running;}
 EventStatus poll()override{if(n){--n;return EventStatus::pending;}return EventStatus::complete;}
 bool quiesce()noexcept override{return true;}
};
int main(){try{
 Credits c{},caps{};c[Resource::task_slots]=c[Resource::event_slots]=c[Resource::cpu_lanes]=1;
 caps=c;caps[Resource::task_slots]=caps[Resource::event_slots]=caps[Resource::cpu_lanes]=3;
 unsigned running=0,done=0,late=0;
 std::vector<MixedWork> w;
 for(Id id=1;id<=12;++id)w.push_back({id,c,{},{},{},[]{return true;},[&,id](const Operation&o){
  if(done>=1&&done<7){need(running==0);++late;}
  return std::make_unique<E>(o,id==1?0:5,running);
 },{},[&]{++done;}});
 MixedQueueOptions q{true,{},true};q.future_caps=[caps](uint64_t n,const Credits&){auto v=caps;if(n>=1&&n<7)v[Resource::cpu_lanes]=1;return v;};
 auto s=execute_mixed_frontier(caps,w,false,q);
 need(s.completed==12&&s.proofs==12&&s.policy_updates==2&&s.policy_overcommitted==1&&s.updates_with_live>=1&&s.policy_denials&&late&&running==0&&s.terminal==Credits{});
 q.future_caps=[caps](uint64_t,const Credits&){auto v=caps;++v[Resource::cpu_lanes];return v;};
 bool rejected=false;try{execute_mixed_frontier(caps,w,false,q);}catch(const std::logic_error&){rejected=true;}need(rejected&&running==0);
 std::cout<<"future admission limits and retained in-flight work PASS\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

#include "hetero/mixed_frontier.hpp"
#include <iostream>
using namespace hetero;
void need(bool b){if(!b)throw std::logic_error("resource route contract");}
struct E final:CompletionEvent{
 unsigned n;
 E(const Operation&o,unsigned count):CompletionEvent(o),n(count){}
 EventStatus poll()override{if(n){--n;return EventStatus::pending;}return EventStatus::complete;}
 bool quiesce()noexcept override{return true;}
};
int main(){try{
 Credits c{},g{},kept{},release{},caps{};
 c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
 g[Resource::device_bytes]=g[Resource::task_slots]=g[Resource::event_slots]=1;
 kept=g;kept[Resource::event_slots]=0;
 release[Resource::task_slots]=release[Resource::event_slots]=1;
 caps[Resource::cpu_lanes]=3;caps[Resource::device_bytes]=1;caps[Resource::task_slots]=5;caps[Resource::event_slots]=4;
 for(bool invalid:{false,true}){
  unsigned primary=0,alternate=0,done=0,consumer=0,provided=0;
  MixedQueueOptions q{true,{},true};
  q.park_resources=true;q.prepared_cpu_to_device=true;
  q.future_caps=[caps](uint64_t n,const Credits&){auto a=caps;if(n>=1&&n<8)a[Resource::cpu_lanes]=1;return a;};
  bool denied=false;
  try{
   auto stats=execute_streaming_frontier(caps,[&]()->std::optional<MixedGeneration>{
    if(provided++)return {};
    MixedGeneration f;
    for(Id id=1;id<=12;++id){
     f.work.push_back({id,c,{},{},{},[]{return true;},[&,id](const Operation&o){++primary;return std::make_unique<E>(o,id==1?0:8);},{},[&]{++done;}});
     if(id>=4)f.alternatives.push_back({invalid&&id==4?99:id,g,kept,release,DataVersion{1,id,1},[]{return true;},[&](const Operation&o){++alternate;return std::make_unique<E>(o,1);},[&](const Operation&o){++consumer;return std::make_unique<E>(o,1);},[&]{++done;}});
    }
    return f;
   },false,q,2,32);
   need(!invalid&&stats.completed==12&&done==12&&primary+alternate==12&&alternate==consumer&&alternate>0&&stats.route_changes==alternate&&stats.proofs==12+alternate&&stats.resource_parks>0&&stats.resource_parks==stats.resource_wakes&&stats.policy_overcommitted==1&&stats.terminal==Credits{});
  }catch(const std::logic_error&){denied=true;}
  need(denied==invalid);if(invalid)need(primary==0&&alternate==0);
 }
 std::cout<<"resource parking, pre-admission alternative and rejection PASS\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

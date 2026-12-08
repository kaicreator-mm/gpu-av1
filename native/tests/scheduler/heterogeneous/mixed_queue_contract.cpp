#include "hetero/mixed_frontier.hpp"
#include <iostream>
#include <stdexcept>
using namespace hetero;
void need(bool v,const char* m){if(!v)throw std::logic_error(m);}
struct Event final:CompletionEvent{
    unsigned left;bool fail;bool& quiet;
    Event(const Operation& o,unsigned n,bool f,bool& q):CompletionEvent(o),left(n),fail(f),quiet(q){}
    EventStatus poll()override{if(fail)return EventStatus::failed;if(left){--left;return EventStatus::pending;}return EventStatus::complete;}
    bool quiesce()noexcept override{quiet=true;return true;}
};
int main(){try{
    Credits caps{},c{},kept{},release{};caps[Resource::task_slots]=4;caps[Resource::event_slots]=3;
    c[Resource::task_slots]=c[Resource::event_slots]=1;
    auto g=c;g[Resource::task_slots]=2;kept[Resource::task_slots]=1;release=c;
    bool submitted=false,produced=false,finished=false,quiet=false;
    std::vector<MixedWork> w;
    w.push_back({1,g,kept,release,DataVersion{1,1,1},[]{return true;},[&](const Operation&o){submitted=true;return std::make_unique<Event>(o,3,false,quiet);},[&](const Operation&o){produced=true;return std::make_unique<Event>(o,4,false,quiet);},[&]{finished=true;}});
    for(Id i=2;i<=4;i++)w.push_back({i,c,{},{},{},[]{return true;},[&,i](const Operation&o){
        if(i==2)need(submitted&&!produced,"submit phase");
        if(i==3)need(produced&&!finished,"producer phase");
        if(i==4)need(finished,"final phase");
        return std::make_unique<Event>(o,0,false,quiet);
    },{},{}});
    std::vector<MixedEdge> edges{{1,2,MixedPhase::submitted},{1,3,MixedPhase::produced},{1,4,MixedPhase::finished}};
    auto s=execute_mixed_frontier(caps,w,false,{true,edges});
    need(s.completed==4&&s.proofs==5&&s.terminal==Credits{}&&s.dependency_edges==3,"queue terminal");
    submitted=false;edges.push_back({4,1,MixedPhase::finished});
    bool rejected=false;try{execute_mixed_frontier(caps,w,false,{true,edges});}catch(const std::logic_error&){rejected=true;}
    need(rejected&&!submitted,"cycle preflight");edges.pop_back();edges.push_back(edges.front());
    rejected=false;try{execute_mixed_frontier(caps,w,false,{true,edges});}catch(const std::logic_error&){rejected=true;}
    need(rejected&&!submitted,"duplicate preflight");
    edges={{1,2,MixedPhase::finished}};
    bool dependent=false;quiet=false;
    std::vector<MixedWork> fault{{1,c,{},{},{},[]{return true;},[&](const Operation&o){return std::make_unique<Event>(o,0,true,quiet);},{},{}},
      {2,c,{},{},{},[]{return true;},[&](const Operation&o){dependent=true;return std::make_unique<Event>(o,0,false,quiet);},{},{}}};
    rejected=false;try{execute_mixed_frontier(caps,fault,false,{true,edges});}catch(const std::logic_error&){rejected=true;}
    need(rejected&&quiet&&!dependent,"failure not publication");
    std::cout<<"mixed queue phase, cycle, duplicate and failure contracts PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

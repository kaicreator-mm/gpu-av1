#include "hetero/completion_signal.hpp"
#include "hetero/mixed_frontier.hpp"
#include <thread>
#include <iostream>
#include <stdexcept>
using namespace hetero;
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
struct Pending final:CompletionEvent{
    unsigned n=3;bool& quiet;
    Pending(const Operation& o,bool& q):CompletionEvent(o),quiet(q){}
    EventStatus poll()override{return n--?EventStatus::pending:EventStatus::failed;}
    bool quiesce()noexcept override{quiet=true;return true;}
};
int main(){try{
    auto signal=std::make_shared<CompletionSignal>();
    signal->notify(CompletionKind::cpu);signal->notify(CompletionKind::dma);
    need(signal->wait(100000)&&!signal->wait(10000),"coalesced early wake");
    std::thread worker([&]{signal->notify(CompletionKind::score);});worker.join();
    need(signal->wait(100000)&&signal->count(CompletionKind::score)==1,"cross-thread wake");
    bool quiet=false,dependent=false;
    Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;
    std::vector<MixedWork> work{{1,c,{},{},{},[]{return true;},[&](const Operation& o){signal->notify(CompletionKind::dma);return std::make_unique<Pending>(o,quiet);},{},{}},
      {2,c,{},{},{},[]{return true;},[&](const Operation& o){dependent=true;return std::make_unique<Pending>(o,quiet);},{},{}}};
    std::vector<MixedEdge> edges{{1,2,MixedPhase::finished}};
    bool rejected=false;try{execute_mixed_frontier(c,work,false,{true,edges,true,0,signal,10000});}catch(const std::logic_error&){rejected=true;}
    need(rejected&&quiet&&!dependent&&!signal->errors(),"wake is not proof");
    std::cout<<"completion signal contracts PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

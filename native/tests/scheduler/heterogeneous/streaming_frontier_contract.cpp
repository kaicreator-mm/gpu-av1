#include "hetero/mixed_frontier.hpp"
#include <iostream>
using namespace hetero;
void need(bool b){if(!b)throw std::logic_error("stream contract");}
struct E final:CompletionEvent{
    unsigned polls;bool fail;bool& quiet;
    E(const Operation&o,unsigned n,bool f,bool&q):CompletionEvent(o),polls(n),fail(f),quiet(q){}
    EventStatus poll()override{if(fail)return EventStatus::failed;if(polls){--polls;return EventStatus::pending;}return EventStatus::complete;}
    bool quiesce()noexcept override{quiet=true;return true;}
};
int main(){try{
    Credits c{},caps{};c[Resource::task_slots]=c[Resource::event_slots]=1;caps=c;caps[Resource::task_slots]=caps[Resource::event_slots]=2;
    bool quiet=false;size_t next=0,finished=0;
    auto s=execute_streaming_frontier(caps,[&]()->std::optional<MixedGeneration>{
        if(next==64)return {};
        Id id=++next;MixedGeneration g;
        g.work.push_back({id,c,{},{},{},[]{return true;},[&,id](const Operation&o){if(id>2)need(finished>=id-2);return std::make_unique<E>(o,id%2?1:6,false,quiet);},{},[&]{++finished;}});
        if(id>2)g.edges.push_back({id-2,id,MixedPhase::finished});
        return g;
    },false,{true,{},true},2,2);
    need(finished==64&&s.completed==64&&s.proofs==64&&s.injected_generations==64&&s.retired_generations==64&&s.descriptor_peak==2&&s.history_peak==2&&s.live_injections>0&&s.terminal==Credits{});
    // Unknown predecessor, duplicate generation identity, and expired history.
    for(int test=0;test<3;test++){
        next=0;bool rejected=false;
        try{execute_streaming_frontier(caps,[&]()->std::optional<MixedGeneration>{
            if(next==8)return {};
            Id id=++next;MixedGeneration g;
            if(test==1&&id==2)id=1;
            g.work.push_back({id,c,{},{},{},[]{return true;},[&](const Operation&o){return std::make_unique<E>(o,0,false,quiet);},{},{}});
            if(test==0&&id==2)g.edges.push_back({999,id,MixedPhase::finished});
            if(test==2&&id==7)g.edges.push_back({1,id,MixedPhase::finished});
            return g;
        },true,{true},2,2);}catch(const std::logic_error&){rejected=true;}
        need(rejected);
    }
    next=0;quiet=false;bool dependent=false,rejected=false;
    try{execute_streaming_frontier(caps,[&]()->std::optional<MixedGeneration>{
        if(next==2)return {};
        Id id=++next;MixedGeneration g;
        g.work.push_back({id,c,{},{},{},[]{return true;},[&,id](const Operation&o){if(id==2)dependent=true;return std::make_unique<E>(o,0,id==1,quiet);},{},{}});
        if(id==2)g.edges.push_back({1,2,MixedPhase::finished});
        return g;
    },false,{true},2,2);}catch(const std::logic_error&){rejected=true;}
    need(rejected&&quiet&&!dependent);
    std::cout<<"stream bounded injection, proof history, identity and failure PASS\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

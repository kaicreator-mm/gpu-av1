#include "hetero/cuda_completion.hpp"
#include <iostream>
#include <stdexcept>
using namespace hetero;
void need(bool b){if(!b)throw std::runtime_error("completion invariant");}
int main(){
    Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;
    CreditLedger l(c);
    auto unadmitted=l.operation(1);bool launched=false;
    try{CudaCompletion x(unadmitted,[&]{launched=true;},[]{return true;},[]{return true;});need(false);}
    catch(const std::logic_error&){}
    need(!launched);
    auto op=l.operation(2);auto t=l.admit(c,op);need(bool(t));
    bool ready=false;unsigned aborts=0;
    CudaCompletion x(op,[&]{launched=true;},[&]{return ready;},[&]{++aborts;return true;});
    need(launched&&!x.proof()&&x.poll()==EventStatus::pending);
    bool duplicate=false;
    try{CudaCompletion y(op,[]{},[]{return true;},[]{return true;});}catch(const std::logic_error&){duplicate=true;}
    need(duplicate);ready=true;auto proof=x.proof();need(proof&&proof->matches(op));
    l.complete(*t,*proof);need(l.used()==Credits{}&&x.quiesce()&&!aborts);
    auto bad=l.operation(3);auto tb=l.admit(c,bad);need(bool(tb));
    CudaCompletion failure(bad,[]{throw std::runtime_error("launch failure");},[]{return true;},[&]{++aborts;return false;});
    need(failure.poll()==EventStatus::failed&&!failure.proof()&&!failure.quiesce()&&aborts==1);
    l.quarantine(*tb);need(l.live()==1&&l.used()==c);
    CreditLedger l2(c);auto cancel=l2.operation(1);auto tc=l2.admit(c,cancel);need(bool(tc));
    CudaCompletion q(cancel,[]{},[]{return true;},[&]{++aborts;return true;});
    need(q.quiesce()&&q.poll()==EventStatus::failed&&!q.proof()&&aborts==2);
    l2.quarantine(*tc);
    std::cout<<"Host callback contract: admission, pending, duplicate, actual-ready proof, injected launch failure, unsafe quarantine and cancel PASS\n";
}

#include "hetero/rolling_lifetime.hpp"
#include <iostream>
using namespace hetero;
void need(bool b){if(!b)throw std::logic_error("lifetime contract");}
template<class F>void rejects(F f){bool denied=false;try{f();}catch(const std::logic_error&){denied=true;}need(denied);}
int main(){try{
    RollingLifetimeCompiler c(2,4,16);
    ReplicaSlot a{{{1,1,1},2},1,1024},b{{{1,2,1},2},2,1024},next{{{1,3,1},2},1,1024};
    c.initial(a);c.publish(b,1,MixedPhase::finished);
    c.read(a.replica,2,MixedPhase::produced);c.read(b.replica,2,MixedPhase::finished);
    c.read(a.replica,3,MixedPhase::finished);
    c.publish(next,4,MixedPhase::finished);
    c.read(next.replica,5,MixedPhase::produced);
    c.dependency(2,4,MixedPhase::finished);
    auto edges=c.take_edges();
    need(edges.size()==4&&c.slots()==2&&c.reader_peak()==2);
    need(edges[0].from==1&&edges[0].to==2&&edges[0].phase==MixedPhase::finished);
    need(edges[1].from==2&&edges[1].to==4&&edges[1].phase==MixedPhase::finished);
    need(edges[2].from==3&&edges[2].to==4&&edges[2].phase==MixedPhase::finished);
    need(edges[3].from==4&&edges[3].to==5&&edges[3].phase==MixedPhase::finished);
    rejects([&]{c.read(a.replica,6,MixedPhase::finished);});
    rejects([&]{c.read(next.replica,5,MixedPhase::finished);});
    rejects([&]{c.publish({{{1,4,1},2},1,2048},6,MixedPhase::finished);});
    rejects([&]{c.publish({{{1,4,1},3},1,1024},6,MixedPhase::finished);});
    rejects([&]{c.publish({{{1,4,1},2},3,1024},6,MixedPhase::finished);});
    rejects([&]{c.publish({{{1,1,1},2},1,1024},6,MixedPhase::finished);});
    c.publish({{{1,4,1},2},1,1024},6,MixedPhase::finished);
    auto e=c.take_edges();need(e.size()==2&&e[0].from==4&&e[1].from==5);
    std::cout<<"rolling slot publication, reader union, reuse and stale rejection PASS\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

#include "gav1/executor.hpp"
#include <atomic>
#include <thread>
#include <stdexcept>
#include <cstdio>
using namespace gav1;
#define CHECK(x) do{if(!(x)){std::fprintf(stderr,"failure %d\n",__LINE__);return 1;}}while(0)
int main(){
    Executor ex(2,4);std::atomic<bool> release=false;int published=0,a=0,b=0,c=0;std::thread::id worker;
    // Task1 stays in flight until task0 commits: a window-end barrier
    // would deadlock. Task2 may read state only after task0's commit.
    std::vector<ExecutionTask> g{
        {{{},[&]{a=5;worker=std::this_thread::get_id();},[&]{published=a;release=true;}},{}},
        {{{},[&]{while(!release.load())std::this_thread::yield();b=7;},[]{}},{}},
        {{{0,1},[&]{if(published!=5)throw std::runtime_error("commit dependency");c=published+b;},[]{}},{0}}
    };
    auto s=ex.run(g);CHECK(c==12&&s.commit_order==std::vector<uint32_t>({0,1,2})&&!ex.poisoned());
    std::thread::id ids[2];std::atomic<int> n=0;
    std::vector<ExecutionTask> h{
        {{{},[&]{ids[0]=std::this_thread::get_id();++n;while(n.load()<2)std::this_thread::yield();},[]{}},{}},
        {{{},[&]{ids[1]=std::this_thread::get_id();++n;},[]{}},{}}
    };
    auto t=ex.run(h);CHECK(t.peak_in_flight==2&&ids[0]!=ids[1]&&(worker==ids[0]||worker==ids[1]));
    // Invalid graph is rejected before execution and does not poison.
    h[0].committed_dependencies={1};try{ex.run(h);return 2;}catch(const std::invalid_argument&){}
    CHECK(!ex.poisoned());
    int count=0;
    h={{{{},[]{throw std::runtime_error("compute fault");},[&]{++count;}},{}},{{{},[]{},[&]{++count;}},{0}}};
    try{ex.run(h);return 3;}catch(const std::runtime_error&){}
    CHECK(ex.poisoned()&&count==0);
    try{ex.run(h);return 4;}catch(const std::logic_error&){}
    Executor ex2(1,2);h={{{{},[]{},[]{throw std::runtime_error("commit fault");}},{}},{{{},[&]{++count;},[]{}},{0}}};
    try{ex2.run(h);return 5;}catch(const std::runtime_error&){}
    CHECK(ex2.poisoned()&&count==0);
    return 0;
}

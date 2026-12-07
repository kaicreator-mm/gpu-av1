#include "gav1/runtime.hpp"
#include <atomic>
#include <barrier>
#include <thread>
#include <stdexcept>
#include <vector>
#include <cstdio>
using namespace gav1;
#define CHECK(x) do{if(!(x)){std::fprintf(stderr,"failure %d\n",__LINE__);return 1;}}while(0)
int main(){
    std::barrier gate(2);std::atomic<bool> second=false;int result[3]={};std::vector<int> order;
    std::vector<RuntimeTask> graph{
        {{},[&]{gate.arrive_and_wait();while(!second.load())std::this_thread::yield();result[0]=7;},[&]{order.push_back(result[0]);}},
        {{},[&]{gate.arrive_and_wait();result[1]=11;second.store(true);},[&]{order.push_back(result[1]);}},
        {{0,1},[&]{result[2]=result[0]+result[1];},[&]{order.push_back(result[2]);}}};
    auto r=run_ready_graph(graph,2,3);CHECK(r.peak_in_flight==2&&(order==std::vector<int>{7,11,18}));
    CHECK(r.commit_order==std::vector<uint32_t>({0,1,2}));
    int committed=0;graph={{{},[]{throw std::runtime_error("fault");},[&]{++committed;}},{{0},[]{},[&]{++committed;}}};
    try{run_ready_graph(graph,2,2);return 2;}catch(const std::runtime_error&){}
    CHECK(committed==0);
    graph[0].dependencies={1};try{run_ready_graph(graph,2,2);return 3;}catch(const std::invalid_argument&){}
    try{run_ready_graph(graph,2,1);return 4;}catch(const std::invalid_argument&){}
    return 0;
}

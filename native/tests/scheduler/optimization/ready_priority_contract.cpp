#include "hetero/ready_priority.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {size_t checks{};void need(bool b){++checks;if(!b)throw std::logic_error("ready priority contract");}}
int main(){
    // Chain with independent side branch: only the supplied ready set
    // participates, not the more costly but not-ready downstream node.
    std::array<uint64_t,5> chain{20,100,70,200,10};
    std::array<size_t,3> ready{0,1,4};
    auto a=order_ready_prefix(ready,chain,3);
    need(a.status==ReadyOrderStatus::valid&&a.steps==std::vector<size_t>{1,0,4}&&a.examined==3);
    a=order_ready_prefix(ready,chain,0);
    need(a.status==ReadyOrderStatus::valid&&a.steps==std::vector<size_t>{0,1,4}&&!a.examined);
    // Fan-in: two equally critical producers preserve the original order.
    std::array<uint64_t,5> join{70,70,30,10,100};
    ready={2,1,0};
    a=order_ready_prefix(ready,join,3);
    need(a.status==ReadyOrderStatus::valid&&a.steps==std::vector<size_t>{1,0,2});
    a=order_ready_prefix(ready,join,2);
    need(a.steps==std::vector<size_t>{1,2,0}&&a.examined==2);
    ready={0,0,2};need(order_ready_prefix(ready,join,3).status==ReadyOrderStatus::invalid);
    ready={0,5,2};need(order_ready_prefix(ready,join,3).status==ReadyOrderStatus::invalid);
    ready={0,1,2};join[1]=0;need(order_ready_prefix(ready,join,3).status==ReadyOrderStatus::invalid);
    need(order_ready_prefix(ready,join,1025).status==ReadyOrderStatus::bounds);
    need(order_ready_prefix({},std::vector<uint64_t>(4097,1),0).status==ReadyOrderStatus::bounds);
    need(order_ready_prefix(std::vector<size_t>(1025),join,0).status==ReadyOrderStatus::bounds);
    a=order_ready_prefix({},join,2);need(a.status==ReadyOrderStatus::valid&&a.steps.empty()&&!a.examined);
    std::cout<<"ready priority: "<<checks<<" checks passed\n";
}

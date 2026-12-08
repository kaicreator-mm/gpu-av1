#include "hetero/prepared_binding.hpp"
#include <array>
#include <iostream>
using namespace hetero;
void need(bool b){if(!b)throw std::logic_error("binding test");}
template<class F>void reject(F f){bool bad=false;try{f();}catch(const std::logic_error&){bad=true;}need(bad);}
int main(){try{
 Credits c{},g{},k{},r{},caps{};
 c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
 g[Resource::device_bytes]=g[Resource::task_slots]=g[Resource::event_slots]=1;
 k=g;k[Resource::event_slots]=0;r[Resource::task_slots]=r[Resource::event_slots]=1;
 caps[Resource::cpu_lanes]=2;caps[Resource::device_bytes]=2;caps[Resource::task_slots]=4;caps[Resource::event_slots]=2;
 auto launch=[](const Operation&)->std::unique_ptr<CompletionEvent>{throw std::logic_error("no launch during binding");};
 MixedWork a{1,c,{},{},{},[]{return true;},launch,{},{}},b{1,g,k,r,DataVersion{1,1,1},[]{return true;},launch,launch,[]{}};
 std::array<Variant,2> v{{{{9,1,7,1,DeviceKind::cpu,8,8,false,true,false,prepared_charge(a)},{}},{{9,2,7,2,DeviceKind::cuda,8,8,false,true,false,prepared_charge(b)},{}}}};
 std::array<DataAccess,1> access{{{{1,2,1},0,8,false}}};
 PlanTask t{{1,9,0,0,{},access,8},7,v,{}};
 auto resolver=[&](const PlanStep& s){return s.device==1?a:b;};
 auto cert=[](const PlanStep&,const SemanticTask&){return true;};
 auto x=bind_prepared_compute(t,1,caps,resolver,cert);need(x.alternative&&x.primary.id==1&&x.alternative->id==1);
 reject([&]{bind_prepared_compute(t,1,caps,resolver,[](const PlanStep&,const SemanticTask&){return false;});});
 v[1].capability.equivalence=8;reject([&]{bind_prepared_compute(t,1,caps,resolver,cert);});v[1].capability.equivalence=7;
 access[0].write=true;reject([&]{bind_prepared_compute(t,1,caps,resolver,cert);});access[0].write=false;
 v[1].capability.resources[Resource::device_bytes]=2;reject([&]{bind_prepared_compute(t,1,caps,resolver,cert);});v[1].capability.resources=prepared_charge(b);
 // A terminal GPU chain is opt-in and only a fixed primary.
 auto terminal=b;terminal.retained.reset();terminal.kept={};terminal.release={};terminal.consume={};
 std::array<Variant,1> tv{{v[1]}};tv[0].capability.resources=prepared_charge(terminal);
 PlanTask tt{{1,9,0,0,{},access,8},7,tv,{}};
 auto tr=[&](const PlanStep&){return terminal;};
 reject([&]{bind_prepared_compute(tt,2,caps,tr,cert);});
 auto tx=bind_prepared_compute(tt,2,caps,tr,cert,true);need(!tx.primary.retained&&!tx.alternative);
 terminal.release[Resource::event_slots]=1;
 reject([&]{bind_prepared_compute(tt,2,caps,tr,cert,true);});
 terminal.release={};
 reject([&]{bind_prepared_compute(t,1,caps,[&](const PlanStep& s){return s.device==1?a:terminal;},cert,true);});
 PreparedCostBook book;Credits used{};used[Resource::cpu_lanes]=2;
 need(book.prefer(caps,used));
 for(int i=0;i<8;++i){book.observe(false,100);book.observe(true,300);}
 need(!book.prefer(caps,used));for(int i=0;i<64;++i)book.observe(true,50);
 need(book.prefer(caps,used)&&book.samples(true)==72);
 std::cout<<"prepared binding, equivalence, backing, credits and cost veto PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

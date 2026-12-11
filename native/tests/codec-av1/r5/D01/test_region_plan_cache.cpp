#include "region_plan_cache.hpp"
#include <cassert>
#include <iostream>
#include <future>
#include <memory>
#include <string>
using d01::RegionPlanCache;
struct Key { int bytes, cpu, budget; auto operator<=>(const Key&) const=default; };
int main(){
    using Cache=RegionPlanCache<Key,std::unique_ptr<int>,3>;
    int builds=0,execs=0;
    auto build=[&]{++builds;return std::make_unique<int>(42);};
    auto run=[&](const auto& p){++execs;return *p;};
    {Cache c;for(int i=0;i<10;++i)assert(c.run({128,0,64},build,run)==42);
    assert(builds==1&&execs==10);assert((c.close()==std::array<uint64_t,3>{9,1,1}));}
    {Cache c; c.run({128,0,64},build,run);c.run({128,0,32},build,run);c.run({128,1,64},build,run);
    assert((c.close()==std::array<uint64_t,3>{0,3,3}));}
    {Cache c;for(int i=0;i<3;++i)c.run({i,0,64},build,run);
    try{c.run({4,0,64},build,run);assert(false);}catch(const std::logic_error&){}assert(c.failed());
    try{c.run({0,0,64},build,run);assert(false);}catch(const std::logic_error&){}}
    {Cache c;try{c.run({1,0,64},build,[](const auto&)->int{throw std::runtime_error("provider failure");});assert(false);}catch(const std::runtime_error&){}assert(c.failed());}
    {Cache c;try{c.run({1,0,64},[]()->std::unique_ptr<int>{throw std::runtime_error("planner failure");},run);assert(false);}catch(const std::runtime_error&){}assert(c.failed());}
    {Cache c;auto f=std::async(std::launch::async,[&]{try{c.run({1,0,64},build,run);return false;}catch(const std::logic_error&){return true;}});assert(f.get());assert((c.close()==std::array<uint64_t,3>{0,0,0}));}
    {Cache c;c.close();try{c.run({1,0,64},build,run);assert(false);}catch(const std::logic_error&){} }
    std::cout<<"REGION_CACHE_PASS 7/7\n";
}

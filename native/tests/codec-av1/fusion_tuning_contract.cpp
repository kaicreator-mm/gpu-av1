#include "fusion_tuning.hpp"
#include <iostream>
using namespace gav1;
void need(bool x){if(!x)throw std::runtime_error("contract");}
int main(){
 unsigned cases=0;
 for(unsigned lanes:{1u,2u,4u,8u,15u,16u}){
  auto d=resolve_fusion_tuning(lanes,true,true);need(d.depth==std::min(lanes,2u)&&d.jobs==lanes&&d.wait_us==(lanes==1?0u:100u));
  for(unsigned depth=1;depth<=std::min(4u,lanes);++depth)for(unsigned jobs=1;jobs<=lanes;++jobs)for(unsigned wait:{0u,25u,100u,250u,1000u}){
   auto c=resolve_fusion_tuning(lanes,true,true,{wait,depth,jobs});need(c.depth==depth&&c.jobs==jobs&&c.wait_us==(jobs==1?0u:wait));++cases;
  }
  need(resolve_group_count(lanes,false,1)==std::max(4u,lanes));need(resolve_group_count(lanes,false,1,2*lanes)==2*lanes);need(resolve_group_count(lanes,true,64)==64);
  need(required_host_lanes(lanes,true,false)==lanes+1&&required_host_lanes(lanes,true,true)==lanes&&required_host_lanes(lanes,false,false)==lanes);
 }
 auto reject=[](auto f){try{f();return false;}catch(const std::invalid_argument&){return true;}};
 need(reject([]{resolve_fusion_tuning(0,true,true);}));need(reject([]{resolve_fusion_tuning(17,true,true);}));
 need(reject([]{resolve_fusion_tuning(4,true,true,{10001,2,4});}));need(reject([]{resolve_fusion_tuning(4,true,true,{100,5,4});}));
 need(reject([]{resolve_fusion_tuning(4,true,true,{100,2,5});}));need(reject([]{resolve_fusion_tuning(1,true,true,{100,2,1});}));
 need(reject([]{resolve_fusion_tuning(4,true,false,{100,2,4});}));need(reject([]{resolve_fusion_tuning(4,false,false,{25,0,0});}));
 need(reject([]{resolve_fusion_tuning(4,false,true);}));need(reject([]{resolve_group_count(8,false,1,4);}));need(reject([]{resolve_group_count(8,true,4);}));
 need(reject([]{resolve_group_count(8,true,16,16);}));need(reject([]{resolve_group_count(8,false,2);}));need(reject([]{resolve_group_count(8,false,1,65);}));
 need(reject([]{required_host_lanes(16,false,true);}));need(parse_tuning_unsigned("0")==0&&parse_tuning_unsigned("10000")==10000);
 for(auto s:{"","-1","+1","1x","4294967296"})need(reject([&]{parse_tuning_unsigned(s);}));
 std::cout<<"tuning combinations="<<cases<<"; 6 worker counts; 20 negative contracts PASS\n";
}

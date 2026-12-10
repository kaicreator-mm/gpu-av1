#pragma once
#include <algorithm>
#include <charconv>
#include <cstdint>
#include <stdexcept>
#include <string_view>
namespace gav1 {
struct FusionTuning {unsigned wait_us=100,depth=0,jobs=0;};
struct ResolvedFusionTuning {unsigned wait_us{},depth{},jobs{};};
inline ResolvedFusionTuning resolve_fusion_tuning(unsigned lanes,bool fused,bool event,FusionTuning t={}){
 if(!lanes||lanes>16||t.wait_us>10000||t.depth>4||t.jobs>lanes||(event&&!fused))
  throw std::invalid_argument("fusion tuning bounds");
 if(!fused){if(t.wait_us!=100||t.depth||t.jobs)throw std::invalid_argument("fusion tuning requires fused mode");return {};}
 const unsigned depth=t.depth?t.depth:(event?std::min(lanes,2u):1u),jobs=t.jobs?t.jobs:lanes;
 if(depth>lanes||(!event&&depth!=1))throw std::invalid_argument("fusion depth admission");
 return {lanes==1||jobs==1?0u:t.wait_us,depth,jobs};
}
inline unsigned parse_tuning_unsigned(std::string_view value){
 unsigned n{};const auto [p,e]=std::from_chars(value.data(),value.data()+value.size(),n);
 if(value.empty()||e!=std::errc{}||p!=value.data()+value.size())throw std::invalid_argument("tuning integer");
 return n;
}
inline unsigned resolve_group_count(unsigned lanes,bool segments,uint64_t source_pairs,unsigned requested=0){
 if(!lanes||lanes>16||!source_pairs||(segments&&requested)||(!segments&&source_pairs!=1))throw std::invalid_argument("group input scope");
 const uint64_t count=segments?source_pairs:requested?requested:std::max(4u,lanes);
 if(count<lanes||count>64)throw std::invalid_argument("group count");
 return unsigned(count);
}
inline unsigned required_host_lanes(unsigned workers,bool prefetch,bool share_loader){
 if(!workers||workers>16||(share_loader&&!prefetch))throw std::invalid_argument("loader policy");
 return workers+unsigned(prefetch&&!share_loader);
}
}

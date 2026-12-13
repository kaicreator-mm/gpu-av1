#pragma once
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <stdexcept>
#include <vector>
namespace gav1 {
// Wire ABI shared with SM70 wrappers. Addresses refer to existing admitted
// resident buffers; the dispatch table never owns them or copies frame data.
struct FusedNumericJob {
 uint64_t source{},reference{},regions{},anchors{},recon{},meta{},summary{},output{};
 uint64_t source_bytes{},reference_bytes{};
 uint32_t count{},reserved{};
};
struct FusedNumericBlock {uint32_t job{},local{};};
static_assert(sizeof(FusedNumericJob)==88&&offsetof(FusedNumericJob,count)==80&&sizeof(FusedNumericBlock)==8);
enum class FusedNumericKind {intra,inter_reference,inter_parallel};
struct FusedNumericPlan {std::vector<FusedNumericJob> jobs;std::vector<FusedNumericBlock> blocks;};
inline FusedNumericPlan make_fused_numeric_plan(FusedNumericKind kind,std::span<const FusedNumericJob> jobs,unsigned max_regions=560,bool compact=false){
 if(jobs.empty()||jobs.size()>16||!max_regions||max_regions>2240)throw std::invalid_argument("fused group bounds");
 if(kind!=FusedNumericKind::intra&&kind!=FusedNumericKind::inter_reference&&kind!=FusedNumericKind::inter_parallel)throw std::invalid_argument("fused kind");
 FusedNumericPlan p; p.jobs.assign(jobs.begin(),jobs.end());
 // Reject overlapping fixed-size writable workspaces and descriptor tables.
 // Output extent is conservatively the largest record per region.
 struct Range {uint64_t begin,end;bool write;};std::vector<Range> ranges;
 auto add=[&](uint64_t address,uint64_t bytes,bool write){
  if(!address||!bytes||address%4||bytes>std::numeric_limits<uint64_t>::max()-address)throw std::invalid_argument("fused address extent");
  ranges.push_back({address,address+bytes,write});
 };
 for(unsigned j=0;j<jobs.size();++j){const auto& x=jobs[j];
  if(!x.source||!x.count||x.count>(compact&&kind!=FusedNumericKind::intra?280u:140u)||x.count>max_regions-p.blocks.size())throw std::invalid_argument("fused region count");
  add(x.source,x.source_bytes,false);add(x.regions,uint64_t(x.count)*20,false);
  const bool reduced=compact&&kind!=FusedNumericKind::intra;
  if(reduced?(x.reserved%4||x.reserved<uint64_t(x.count)*(116+2*256)||x.reserved>uint64_t(x.count)*(116+2*4096)):x.reserved!=0)throw std::invalid_argument("fused compact output extent");
  if(kind==FusedNumericKind::intra){
   if(x.reference||x.reference_bytes||x.anchors||x.recon||x.meta||x.summary)throw std::invalid_argument("fused intra shape");
   add(x.output,uint64_t(x.count)*324,true);
  }else{
   if(!x.reference||x.source_bytes!=x.reference_bytes)throw std::invalid_argument("fused reference");
   add(x.reference,x.reference_bytes,false);
   add(x.anchors,uint64_t(x.count)*4172,true);add(x.recon,uint64_t(x.count)*2*4104,true);
   add(x.meta,uint64_t(x.count)*32,true);add(x.summary,uint64_t(x.count)*116,true);
   add(x.output,reduced?x.reserved:uint64_t(x.count)*(116+4*4096),true);
  }
  for(unsigned i=0;i<x.count;++i)p.blocks.push_back({j,i});
 }
 for(size_t i=0;i<ranges.size();++i)for(size_t j=0;j<i;++j){const auto a=ranges[i],b=ranges[j];
  if((a.write||b.write)&&a.begin<b.end&&b.begin<a.end)throw std::invalid_argument("fused writable alias");
 }
 return p;
}
// Each physical block maps to one original region, each inverse block
// maps to one original region and candidate lane. No global result IDs.
inline FusedNumericBlock fused_inverse_block(const FusedNumericPlan& p,size_t block){return p.blocks.at(block/2);}
}

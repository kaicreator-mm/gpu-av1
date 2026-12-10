#include "fused_numeric_dispatch.hpp"
#include <iostream>
using namespace gav1;
void need(bool ok){if(!ok)throw std::runtime_error("contract");}
FusedNumericJob job(unsigned j,unsigned count,bool intra){
 const uint64_t base=0x10000000ULL+j*0x1000000ULL;
 FusedNumericJob x{};x.source=base;x.source_bytes=0x100000;x.regions=base+0x100000;x.output=base+0xa00000;x.count=count;
 if(!intra){x.reference=base+0x200000;x.reference_bytes=x.source_bytes;x.anchors=base+0x300000;x.recon=base+0x400000;x.meta=base+0x600000;x.summary=base+0x700000;}
 return x;
}
int main(){
 for(auto kind:{FusedNumericKind::intra,FusedNumericKind::inter_reference,FusedNumericKind::inter_parallel}){
  const bool intra=kind==FusedNumericKind::intra;
  std::vector<FusedNumericJob> jobs{job(0,140,intra),job(1,1,intra),job(2,77,intra),job(3,140,intra)};
  auto plan=make_fused_numeric_plan(kind,jobs);need(plan.blocks.size()==358&&plan.jobs.size()==4);
  size_t b=0;for(unsigned j=0;j<jobs.size();++j)for(unsigned i=0;i<jobs[j].count;++i,++b){
   need(plan.blocks[b].job==j&&plan.blocks[b].local==i);
   for(unsigned lane=0;lane<2;++lane){auto x=fused_inverse_block(plan,2*b+lane);need(x.job==j&&x.local==i);}
  }
  // Simulate direct writes into each original job's result extent.
  std::vector<std::vector<unsigned>> out;for(auto x:jobs)out.emplace_back(x.count,999);
  for(auto x:plan.blocks)out[x.job][x.local]=x.local;
  for(auto& x:out)for(unsigned i=0;i<x.size();++i)need(x[i]==i);
  auto reject=[&](auto bad,unsigned cap=560){try{make_fused_numeric_plan(kind,bad,cap);return false;}catch(const std::invalid_argument&){return true;}};
  need(reject(jobs,357));auto bad=jobs;bad[0].count=141;need(reject(bad));bad=jobs;bad[0].count=0;need(reject(bad));
  bad=jobs;bad[1].output=bad[0].output;need(reject(bad));bad=jobs;bad[1].regions=bad[0].output;need(reject(bad));
  bad=jobs;bad[0].output=UINT64_MAX-3;need(reject(bad));bad=jobs;bad[0].reserved=1;need(reject(bad));
  bad=jobs;bad[0].source=bad[1].output;need(reject(bad));bad=jobs;bad[0].regions=0;need(reject(bad));bad=jobs;if(intra)bad[0].reference=1;else bad[0].reference=0;need(reject(bad));
 }
 std::cout<<"3 strategies, 1074 mapped regions, 2148 inverse lane mappings, 30 negative cases PASS\n";
}

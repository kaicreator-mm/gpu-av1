#include "fused_numeric_dispatch.hpp"
#include <iostream>
#include <stdexcept>
using namespace gav1;
static void need(bool ok){if(!ok)throw std::runtime_error("wide compact contract");}
static FusedNumericJob job(unsigned index,unsigned n){
 const uint64_t b=0x10000000ULL+index*0x2000000ULL;
 FusedNumericJob j{};
 j.source=b;j.source_bytes=0x100000;j.reference=b+0x100000;j.reference_bytes=j.source_bytes;
 j.regions=b+0x200000;j.anchors=b+0x300000;j.recon=b+0x600000;
 j.meta=b+0xa00000;j.summary=b+0xb00000;j.output=b+0xc00000;
 j.count=n;j.reserved=n*(116+2*4096);return j;
}
int main(){
 unsigned cases=0;
 for(auto kind:{FusedNumericKind::inter_reference,FusedNumericKind::inter_parallel}){
  std::vector<FusedNumericJob> jobs{job(0,280),job(1,280),job(2,280),job(3,280)};
  auto p=make_fused_numeric_plan(kind,jobs,1120,true);
  need(p.blocks.size()==1120&&p.jobs.size()==4);
  for(unsigned i=0;i<p.blocks.size();++i){
   need(p.blocks[i].job==i/280&&p.blocks[i].local==i%280);
   for(unsigned lane=0;lane<2;++lane){auto b=fused_inverse_block(p,2*i+lane);need(b.job==i/280&&b.local==i%280);}
  }
  ++cases;
  auto reject=[&](const auto& x,unsigned cap=1120,bool compact=true){
   try{make_fused_numeric_plan(kind,x,cap,compact);return false;}catch(const std::invalid_argument&){return true;}
  };
  need(reject(jobs,1119));++cases;
  need(reject(jobs,1120,false));++cases;
  auto bad=jobs;bad[0].count=281;bad[0].reserved=281*(116+2*4096);need(reject(bad));++cases;
  bad=jobs;bad[0].reserved=0;need(reject(bad));++cases;
  bad=jobs;bad[0].reserved=280*(116+2*256)-4;need(reject(bad));++cases;
  bad=jobs;bad[0].reserved=280*(116+2*4096)+4;need(reject(bad));++cases;
  bad=jobs;bad[0].reserved-=1;need(reject(bad));++cases;
  bad=jobs;bad[1].output=bad[0].output;need(reject(bad));++cases;
  bad=jobs;bad[1].regions=bad[0].output;need(reject(bad));++cases;
 }
 auto i=job(0,141);i.reference=i.reference_bytes=i.anchors=i.recon=i.meta=i.summary=i.reserved=0;
 bool refused=false;try{make_fused_numeric_plan(FusedNumericKind::intra,std::span(&i,1),1120,true);}catch(const std::invalid_argument&){refused=true;}
 need(refused);++cases;
 std::cout<<"PASS "<<cases<<" wide/legacy compact dispatch cases, 2240 regions, 4480 inverse mappings\n";
}

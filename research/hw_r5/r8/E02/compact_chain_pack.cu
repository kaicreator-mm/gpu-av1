// Appended to the exact pinned R4 SM70 chain source. Same four launches,
// same candidate decision and header; only the two AC pixel slots are sent.
extern "C" __global__ void fused_chain_rd_pack_compact(
 const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;
 const auto route=blocks[b];const auto j=jobs[route.job];
 const unsigned i=route.local,t=threadIdx.x;
 const auto* regions=reinterpret_cast<const Region*>(j.regions);
 const auto* recon=reinterpret_cast<const gav1::ProjectedInverseOutput*>(j.recon);
 const auto* summary=reinterpret_cast<const ChainSummary*>(j.summary);
 const auto& m=summary[i];const unsigned nn=regions[i].n*regions[i].n;
 const unsigned* offsets=reinterpret_cast<const unsigned*>(regions+j.count);
 unsigned char* dst=reinterpret_cast<unsigned char*>(j.output)+offsets[i];
 if(t<29)reinterpret_cast<int*>(dst)[t]=reinterpret_cast<const int*>(&m)[t];
 dst+=116;
 for(unsigned k=t;k<nn;k+=128){
  if(m.choices[0].accepted)dst[k]=recon[2*i].recon[k];
  if(m.choices[1].accepted)dst[nn+k]=recon[2*i+1].recon[k];
 }
}

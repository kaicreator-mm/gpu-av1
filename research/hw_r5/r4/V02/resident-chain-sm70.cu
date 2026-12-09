// Concatenate after exact inverse.cu, compact wire, compact_inverse.cu,
// and resident-prepare-sm70.cu. GPU-only edge: AnchorResult -> sparse inverse.
__device__ __constant__ int chain_scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
struct ChainCandidate {int active,status,sse,accepted;};
struct ChainSummary {int id,status,q,sse,ac[15],zero_sse,zero_needed;ChainCandidate choices[2];};
static_assert(sizeof(ChainSummary)==116);
__device__ __forceinline__ void chain_inverse_body(unsigned block,const unsigned char* source,const unsigned char* reference,
 const Region* regions,const AnchorResult* anchors,gav1::ProjectedInverseOutput* recon,ChainCandidate* meta,unsigned count){
 unsigned b=block,i=b/2,lane=b%2,t=threadIdx.x;if(i>=count)return;
 const auto d=regions[i];const auto& a=anchors[i];auto& o=recon[b];auto& m=meta[b];
 int n=d.n,tw=min(n,32),nn=n*n;
 __shared__ short coeff[1024],matrix[64*65];
 __shared__ int errors[64],failure,active;
 if(t==0){
  bool sh=false,fu=false,different=false;
  for(int k=0;k<15;k++){fu|=a.ac[k]!=0;if(k<4)sh|=a.ac[k]!=0;else different|=a.ac[k]!=0;}
  active=a.status==0&&(lane?fu&&different:sh);
  m={active,0,-1,0};o.identity=d.id;o.status=0;
 }
 __syncthreads();if(!active)return;
 for(int j=t;j<tw*tw;j+=64)coeff[j]=0;
 __syncthreads();
 if(t<16){int q=t==0?a.q:(!lane&&t>=5?0:a.ac[t-1]);int pos=chain_scan[t];coeff[pos/32*tw+pos%32]=short(q);}
 __syncthreads();
 ResidentInverseView view{n,208,int(d.id),coeff,{reference+d.origin,unsigned(n),d.stride}};
 if(n==16)sm70_inverse_fused_body<16,4>(view,o,matrix,errors,&failure);
 else if(n==32)sm70_inverse_fused_body<32,5>(view,o,matrix,errors,&failure);
 else if(n==64)sm70_inverse_fused_body<64,6>(view,o,matrix,errors,&failure);
 else if(t==0)o.status=-1;
 __syncthreads();
 if(t==0)m.status=o.status;
 if(o.status)return;
 int s=0;for(int j=t;j<nn;j+=64){int z=int(source[d.origin+(j/n)*d.stride+j%n])-o.recon[j];s+=z*z;}
 errors[t]=s;__syncthreads();
 for(int k=32;k;k>>=1){if(t<k)errors[t]+=errors[t+k];__syncthreads();}
 if(t==0){m.sse=errors[0];m.accepted=m.sse<=a.sse;}
}
extern "C" __global__ void chain_inverse(const unsigned char* source,const unsigned char* reference,
 const Region* regions,const AnchorResult* anchors,gav1::ProjectedInverseOutput* recon,ChainCandidate* meta,unsigned count){chain_inverse_body(blockIdx.x,source,reference,regions,anchors,recon,meta,count);}
extern "C" __global__ void fused_chain_inverse(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count){
 const unsigned b=blockIdx.x;if(b/2>=count)return;const auto route=blocks[b/2];const auto j=jobs[route.job];
 chain_inverse_body(2*route.local+b%2,reinterpret_cast<const unsigned char*>(j.source),reinterpret_cast<const unsigned char*>(j.reference),
 reinterpret_cast<const Region*>(j.regions),reinterpret_cast<const AnchorResult*>(j.anchors),reinterpret_cast<gav1::ProjectedInverseOutput*>(j.recon),reinterpret_cast<ChainCandidate*>(j.meta),j.count);
}

__device__ __forceinline__ void chain_publish_body(unsigned block,const unsigned char* source,const unsigned char* reference,
 const Region* regions,const AnchorResult* anchors,const ChainCandidate* meta,ChainSummary* out,unsigned count){
 unsigned i=block,t=threadIdx.x;if(i>=count)return;
 const auto d=regions[i];const auto& a=anchors[i];auto& o=out[i];
 __shared__ long long tmp[128];
 long long z=0;for(int j=t;j<int(d.n*d.n);j+=128){unsigned x=d.origin+j/d.n*d.stride+j%d.n;int diff=int(source[x])-reference[x];z+=diff*diff;}
 int zero=int(sum128(z,tmp));
 if(t==0){o.id=a.id;o.status=a.status;o.q=a.q;o.sse=a.sse;for(int k=0;k<15;k++)o.ac[k]=a.ac[k];o.zero_sse=zero;o.zero_needed=a.q!=0;o.choices[0]=meta[2*i];o.choices[1]=meta[2*i+1];}
}
extern "C" __global__ void chain_publish(const unsigned char* source,const unsigned char* reference,
 const Region* regions,const AnchorResult* anchors,const ChainCandidate* meta,ChainSummary* out,unsigned count){chain_publish_body(blockIdx.x,source,reference,regions,anchors,meta,out,count);}
extern "C" __global__ void fused_chain_publish(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;const auto route=blocks[b];const auto j=jobs[route.job];
 chain_publish_body(route.local,reinterpret_cast<const unsigned char*>(j.source),reinterpret_cast<const unsigned char*>(j.reference),
 reinterpret_cast<const Region*>(j.regions),reinterpret_cast<const AnchorResult*>(j.anchors),reinterpret_cast<const ChainCandidate*>(j.meta),reinterpret_cast<ChainSummary*>(j.summary),j.count);
}


// Shape-bounded RD-ready record. Empty lane slots are zeroed by the
// provider; only eligible pixels are written. No intermediate D2H.
__device__ __forceinline__ void chain_rd_pack_body(unsigned block,const unsigned char* reference,const Region* regions,
 const AnchorResult* anchors,const gav1::ProjectedInverseOutput* recon,const ChainSummary* summary,
 unsigned char* output,unsigned count){
 unsigned i=block,t=threadIdx.x;if(i>=count)return;
 const auto d=regions[i];const auto& a=anchors[i];const auto& m=summary[i];unsigned nn=d.n*d.n;
 const unsigned* offsets=reinterpret_cast<const unsigned*>(regions+count);
 unsigned char* dst=output+offsets[i];auto* header=reinterpret_cast<int*>(dst);
 if(t<29)header[t]=reinterpret_cast<const int*>(&m)[t];
 dst+=116;
 for(unsigned j=t;j<nn;j+=128){
  dst[j]=a.recon[j];
  if(m.choices[0].accepted)dst[nn+j]=recon[2*i].recon[j];
  if(m.choices[1].accepted)dst[2*nn+j]=recon[2*i+1].recon[j];
  if(m.zero_needed)dst[3*nn+j]=reference[d.origin+(j/d.n)*d.stride+j%d.n];
 }
}
extern "C" __global__ void chain_rd_pack(const unsigned char* reference,const Region* regions,
 const AnchorResult* anchors,const gav1::ProjectedInverseOutput* recon,const ChainSummary* summary,
 unsigned char* output,unsigned count){chain_rd_pack_body(blockIdx.x,reference,regions,anchors,recon,summary,output,count);}
extern "C" __global__ void fused_chain_rd_pack(const FusedNumericJob* jobs,const FusedNumericBlock* blocks,unsigned count){
 const unsigned b=blockIdx.x;if(b>=count)return;const auto route=blocks[b];const auto j=jobs[route.job];
 chain_rd_pack_body(route.local,reinterpret_cast<const unsigned char*>(j.reference),reinterpret_cast<const Region*>(j.regions),
 reinterpret_cast<const AnchorResult*>(j.anchors),reinterpret_cast<const gav1::ProjectedInverseOutput*>(j.recon),reinterpret_cast<const ChainSummary*>(j.summary),reinterpret_cast<unsigned char*>(j.output),j.count);
}


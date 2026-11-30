// Bounded synthetic kernels; no AV1 normative semantics.
using u32=unsigned int;
using u64=unsigned long long;
static_assert(sizeof(u32)==4 && sizeof(u64)==8,"ABI");
// Descriptor: source offset, candidate offset, length, metric (0 SAD, 1 SSD).
__device__ u32 term(unsigned char a,unsigned char b,u32 metric){
 int d=int(a)-int(b); return metric?u32(d*d):u32(d<0?-d:d);
}
extern "C" __global__ void metric_serial(const unsigned char* p,const u32* desc,u64* out,u32 count){
 u32 i=blockIdx.x*blockDim.x+threadIdx.x;
 if(i>=count)return;
 const u32* d=desc+4*i;u64 sum=0;
 for(u32 j=0;j<d[2];++j)sum+=term(p[d[0]+j],p[d[1]+j],d[3]);
 out[i]=sum;
}
extern "C" __global__ void metric_cta(const unsigned char* p,const u32* desc,u64* out,u32 count){
 u32 i=blockIdx.x;if(i>=count)return;
 const u32* d=desc+4*i;
 // Exactly 128 threads, four full warps; 4096*65025 fits u32.
 u32 v=0,t=threadIdx.x;
 for(u32 j=t;j<d[2];j+=blockDim.x)v+=term(p[d[0]+j],p[d[1]+j],d[3]);
 for(int k=16;k>0;k>>=1)v+=__shfl_down_sync(0xffffffffu,v,k);
 __shared__ u32 warp[4];
 if((t&31)==0)warp[t>>5]=v;
 __syncthreads();
 if(t==0)out[i]=u64(warp[0])+warp[1]+warp[2]+warp[3];
}
// Trial descriptor 65 signed words: state[14], count, overlay flag, limit, 8*6 steps.
// Output 19 unsigned words: disposition(0 valid/1 range/2 overflow), executed,
// cost (0 on invalid), materializations, ordinal, final state[14] (0 on invalid).
__device__ u32 read_field(const u32* base,const u32* full,const u32* overlay,u32 mask,bool materialized,u32 i){
 return materialized?full[i]:((mask&(1u<<i))?overlay[i]:base[i]);
}
extern "C" __global__ void trial(const int* input,u32* output,u32 count){
 u32 id=blockIdx.x*blockDim.x+threadIdx.x;if(id>=count)return;
 const int* d=input+65*id;u32* out=output+19*id;
 u32 base[14],full[14],overlay[14]={0};
 bool materialized=d[15]==0;u32 mask=0,conversions=0,cost=0,executed=0,status=0;
 for(u32 i=0;i<14;++i){base[i]=u32(d[i]);if(materialized)full[i]=base[i];}
 for(int step=0;step<d[14];++step){
  const int* s=d+17+6*step;u32 i=u32(s[0]),j=u32(s[1]),mode=u32(s[3]),sym=u32(s[4]);
  ++executed;
  int r=int(read_field(base,full,overlay,mask,materialized,j))+s[2];
  if(r<0||r>255){status=1;break;}
  u32 n=read_field(base,full,overlay,mask,materialized,13);
  if(n==65535){status=2;break;}
  u32 c=read_field(base,full,overlay,mask,materialized,12);
  u32 p=read_field(base,full,overlay,mask,materialized,8+sym);
  int md=int(mode)-int(read_field(base,full,overlay,mask,materialized,4+i));
  int diff=r-s[5];cost+=u32(diff*diff)+1+u32(md<0?-md:md)+p+c%4;
  u32 ix[5]={i,4+i,8+sym,12,13};
  u32 val[5]={u32(r),mode,p<32?p+1:32,(3*c+sym+mode)%65536,n+1};
  if(!materialized){
   u32 next=mask;
   for(int k=0;k<5;++k)if(read_field(base,full,overlay,mask,false,ix[k])!=val[k])next|=1u<<ix[k];
   if(__popc(next)>d[16]){
    for(u32 k=0;k<14;++k)full[k]=read_field(base,full,overlay,mask,false,k);
    materialized=true;++conversions;
   }else{
    for(int k=0;k<5;++k)if(next&(1u<<ix[k]))overlay[ix[k]]=val[k];
    mask=next;continue;
   }
  }
  for(int k=0;k<5;++k)full[ix[k]]=val[k];
 }
 out[0]=status;out[1]=executed;out[2]=status?0:cost;out[3]=conversions;out[4]=id;
 for(u32 k=0;k<14;++k)out[5+k]=status?0:read_field(base,full,overlay,mask,materialized,k);
}
// B03 finite device payload: one block per frame, identity alongside bytes.
extern "C" __global__ void payload(const u32* input,u32* output,u32 generation,u32 frame,u32 epoch){
 u32 i=threadIdx.x;
 if(i<256)output[i]=(input[i]^((generation<<16)|epoch))+frame+i;
 if(i==0){output[256]=generation;output[257]=frame;output[258]=epoch;}
}

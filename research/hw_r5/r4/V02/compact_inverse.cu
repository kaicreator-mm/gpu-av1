// Compiled after the pinned inverse.cu arithmetic and compact wire header.
#ifdef __CUDACC__
extern "C" __global__ void inverse_blocks_compact(const gav1::CompactInverseInput* in,gav1::CompactInverseOutput* out,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;int t=threadIdx.x;const auto& a=in[b];auto& o=out[b];
 int size=a.size,qi=a.qindex,n=lg(size),tw=size<32?size:32;
 __shared__ int matrix[4096],errors[64],failure;
 int local[64];int e=0;
 if(t==0){o.identity=a.identity;o.status=0;failure=0;}
 if(t<size){
  for(int j=0;j<size;j++){int p=t*tw+j;int v=t<tw&&j<tw?dq(a.coeff[p],qi,size,p):0;local[j]=v;if(t<tw&&j<tw)o.dequant[p]=short(v);}
  e=transform(local,n);errors[t]=e?1+t*4096+e:0;
  for(int j=0;j<size;j++)matrix[t*size+j]=clamp16(round2(local[j],rowshift(size)));
 }
 __syncthreads();
 if(t==0){for(int i=0;i<size;i++)if(errors[i]){failure=errors[i];break;}o.status=failure;}
 __syncthreads();if(failure)return;
 // Transform bounds values to int16 before round2; pixel clamps to uint8.
 if(t<size){for(int i=0;i<size;i++)local[i]=matrix[i*size+t];e=transform(local,n);errors[t]=e?1+64*4096+t*4096+e:0;
  for(int i=0;i<size;i++){int z=round2(local[i],4),p=i*size+t;o.residual[p]=short(z);o.recon[p]=static_cast<unsigned char>(pixel(a.prediction[p],z));}
 }
 __syncthreads();if(t==0){for(int i=0;i<size;i++)if(errors[i]){o.status=errors[i];break;}}
}
#endif

// Device-local validation and projection: full intermediate never leaves GPU.
#ifdef __CUDACC__
extern "C" __global__ void inverse_project(const gav1::CompactInverseInput* input,const gav1::CompactInverseOutput* full,gav1::ProjectedInverseOutput* output,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;const auto& a=input[b];const auto& f=full[b];auto& o=output[b];
 __shared__ int bad;unsigned t=threadIdx.x;
 if(t==0){bad=f.identity!=a.identity||f.status<0;o.identity=f.identity;o.status=f.status;}
 __syncthreads();
 if(f.status==0){for(int p=int(t);p<a.size*a.size;p+=blockDim.x){int z=f.residual[p],r=f.recon[p];if(z < -16384||z > 16383||r!=pixel(a.prediction[p],z))atomicExch(&bad,1);o.recon[p]=f.recon[p];}}
 __syncthreads();if(t==0&&bad)o.status=-1;
}
#endif

// SM70 specialized fused inverse and narrow projection. The row stage
// is exactly int16 after clamp; use a transposed padded shared matrix.
// The shape branch is uniform across the CTA. No full global intermediate.
#ifdef __CUDACC__
template<int N,int L,class Input> __device__ __forceinline__ void sm70_inverse_fused_body(const Input& a,gav1::ProjectedInverseOutput& o,short* matrix,int* errors,int* failure){
 const int t=threadIdx.x;constexpr int TW=N<32?N:32;
 int values[N];int e=0;
 if(t==0){o.identity=a.identity;o.status=0;*failure=0;}
 if(t<N){
  #pragma unroll
  for(int j=0;j<N;++j)values[j]=t<TW&&j<TW?dq(a.coeff[t*TW+j],a.qindex,N,t*TW+j):0;
  e=transform(values,L);errors[t]=e?1+t*4096+e:0;
  #pragma unroll
  for(int j=0;j<N;++j)matrix[j*65+t]=static_cast<short>(clamp16(round2(values[j],2)));
 }
 __syncthreads();
 if(t==0){for(int i=0;i<N;++i)if(errors[i]){*failure=errors[i];break;}o.status=*failure;}
 __syncthreads();if(*failure)return;
 if(t<N){
  #pragma unroll
  for(int j=0;j<N;++j)values[j]=matrix[t*65+j];
  e=transform(values,L);errors[t]=e?1+64*4096+t*4096+e:0;
  #pragma unroll
  for(int i=0;i<N;++i){
   int z=round2(values[i],4),p=i*N+t;
   // PTX signed clamp, exact integer semantics. This is inline PTX,
   // not a hand-written SASS binary.
   int x=int(a.prediction[p])+z;
   asm("max.s32 %0, %1, 0;\n\tmin.s32 %0, %0, 255;" : "=r"(x) : "r"(x));
   o.recon[p]=static_cast<unsigned char>(x);
  }
 }
 __syncthreads();if(t==0){for(int i=0;i<N;++i)if(errors[i]){o.status=errors[i];break;}}
}
extern "C" __global__ void inverse_sm70_fused(const gav1::CompactInverseInput* in,gav1::ProjectedInverseOutput* out,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;const auto& a=in[b];auto& o=out[b];
 __shared__ short matrix[64*65];__shared__ int errors[64],failure;
 if(a.size==16)sm70_inverse_fused_body<16,4>(a,o,matrix,errors,&failure);
 else if(a.size==32)sm70_inverse_fused_body<32,5>(a,o,matrix,errors,&failure);
 else if(a.size==64)sm70_inverse_fused_body<64,6>(a,o,matrix,errors,&failure);
 else if(threadIdx.x==0){o.identity=a.identity;o.status=-1;}
}
#endif

// Same integer arithmetic, immutable byte offsets, shared prediction storage.
#ifdef __CUDACC__
struct SharedInverseView { int size,qindex,identity;const short* coeff;const unsigned char* prediction; };
extern "C" __global__ void inverse_sm70_shared(const unsigned char* wire,gav1::ProjectedInverseOutput* out,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;
 const auto& h=reinterpret_cast<const gav1::SharedInverseInput*>(wire)[b];
 SharedInverseView a{h.size,h.qindex,h.identity,reinterpret_cast<const short*>(wire+h.coeff_offset),wire+h.prediction_offset};
 auto& o=out[b];__shared__ short matrix[64*65];__shared__ int errors[64],failure;
 if(a.size==16)sm70_inverse_fused_body<16,4>(a,o,matrix,errors,&failure);
 else if(a.size==32)sm70_inverse_fused_body<32,5>(a,o,matrix,errors,&failure);
 else if(a.size==64)sm70_inverse_fused_body<64,6>(a,o,matrix,errors,&failure);
 else if(threadIdx.x==0){o.identity=a.identity;o.status=-1;}
}
#endif

#ifdef __CUDACC__
struct ResidentPrediction {
 const unsigned char* base;unsigned size,stride;
 __device__ __forceinline__ unsigned char operator[](unsigned i)const{return base[(i/size)*stride+i%size];}
};
struct ResidentInverseView {int size,qindex,identity;const short* coeff;ResidentPrediction prediction;};
extern "C" __global__ void inverse_sm70_reference(const unsigned char* wire,gav1::ProjectedInverseOutput* out,unsigned count,const unsigned char* reference){
 unsigned b=blockIdx.x;if(b>=count)return;const auto& h=reinterpret_cast<const gav1::ResidentInverseInput*>(wire)[b];
 ResidentInverseView a{h.size,h.qindex,h.identity,reinterpret_cast<const short*>(wire+h.coeff_offset),{reference+h.reference_offset,unsigned(h.size),h.stride}};
 auto& o=out[b];__shared__ short matrix[64*65];__shared__ int errors[64],failure;
 if(a.size==16)sm70_inverse_fused_body<16,4>(a,o,matrix,errors,&failure);
 else if(a.size==32)sm70_inverse_fused_body<32,5>(a,o,matrix,errors,&failure);
 else if(a.size==64)sm70_inverse_fused_body<64,6>(a,o,matrix,errors,&failure);
 else if(threadIdx.x==0){o.identity=a.identity;o.status=-1;}
}
#endif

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

// Scoped sparse, constant-prediction intra inverse. Compile after resident chain.
struct IntraSparseInput { int size,qindex,identity,prediction,q[16]; };
static_assert(sizeof(IntraSparseInput)==80);
struct ConstantPrediction {
 int value;
 __device__ __forceinline__ int operator[](unsigned)const{return value;}
};
struct IntraSparseView {int size,qindex,identity;const short* coeff;ConstantPrediction prediction;};
extern "C" __global__ void intra_sparse_inverse_sm70(const IntraSparseInput* input,gav1::ProjectedInverseOutput* output,unsigned count){
 const unsigned b=blockIdx.x,t=threadIdx.x;if(b>=count)return;
 const auto& a=input[b];auto& o=output[b];const int n=a.size,tw=min(n,32);
 if((n!=16&&n!=32&&n!=64)||a.qindex!=208||a.prediction<0||a.prediction>255){if(!t){o.identity=a.identity;o.status=-1;}return;}
 __shared__ short coeff[1024],matrix[64*65];
 __shared__ int errors[64],failure;
 for(int i=t;i<tw*tw;i+=64)coeff[i]=0;
 __syncthreads();
 if(t<16){const int pos=chain_scan[t];coeff[pos/32*tw+pos%32]=short(a.q[t]);}
 __syncthreads();
 IntraSparseView view{n,a.qindex,a.identity,coeff,{a.prediction}};
 if(n==16)sm70_inverse_fused_body<16,4>(view,o,matrix,errors,&failure);
 else if(n==32)sm70_inverse_fused_body<32,5>(view,o,matrix,errors,&failure);
 else sm70_inverse_fused_body<64,6>(view,o,matrix,errors,&failure);
}

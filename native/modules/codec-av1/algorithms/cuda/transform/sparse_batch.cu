// Include the existing, accepted integer arithmetic without copying it.
#include "inverse.cu"
// Compact bounded input: 20 int32 words (n, qindex, ordinal, eob, scan16),
// followed by packed source and predictor. Output: ordinal,status,SSE,recon.
extern "C" __global__ void r5_sparse_reconstruct(const unsigned char* in,unsigned char* out,const unsigned* offsets,unsigned count){
    unsigned b=blockIdx.x,t=threadIdx.x;if(b>=count)return;
    const unsigned* h=offsets+b*2;
    const int* a=reinterpret_cast<const int*>(in+h[0]);
    int* o=reinterpret_cast<int*>(out+h[1]);
    int n=a[0],qi=a[1],tw=n<32?n:32;
    const unsigned char* src=reinterpret_cast<const unsigned char*>(a+20);
    const unsigned char* pred=src+n*n;
    unsigned char* rec=reinterpret_cast<unsigned char*>(o+3);
    __shared__ int matrix[5*64],errors[64],failure;
    constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
    if(t==0){o[0]=a[2];o[1]=0;o[2]=-1;failure=0;}
    if(t<5){
        int v[64]={};bool nonzero=false;
        for(int k=0;k<16;++k){int pos=scan[k];if(pos/32==int(t)){v[pos%32]=dq(a[4+k],qi,n,t*tw+pos%32);nonzero|=v[pos%32]!=0;}}
        int e=nonzero?transform(v,lg(n)):0;errors[t]=e?1+t*4096+e:0;
        for(int j=0;j<n;++j)matrix[t*n+j]=clamp16(round2(v[j],rowshift(n)));
    }
    __syncthreads();
    if(t==0){for(int i=0;i<5;++i)if(errors[i]){failure=errors[i];break;}o[1]=failure;}
    __syncthreads();if(failure)return;
    int sse=0;
    if(t<unsigned(n)){
        int v[64]={};for(int j=0;j<5;++j)v[j]=matrix[j*n+t];
        int e=transform(v,lg(n));errors[t]=e?1+64*4096+t*4096+e:0;
        for(int j=0;j<n;++j){int i=j*n+t,z=pixel(pred[i],round2(v[j],4));rec[i]=z;int d=int(src[i])-z;sse+=d*d;}
    }
    __syncthreads();
    if(t==0){for(int i=0;i<n;++i)if(errors[i]){failure=errors[i];break;}o[1]=failure;}
    __syncthreads();if(failure)return;
    errors[t]=sse;__syncthreads();
    for(int k=32;k;k>>=1){if(t<unsigned(k))errors[t]+=errors[t+k];__syncthreads();}
    if(t==0)o[2]=errors[0];
}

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

// Encoder-side bounded projection, not a normative forward transform.
// One warp per low-frequency coefficient. Reuse Q12 cosine and q tables.
// Inverse scaling for TX16/32/64: row shift2, final shift4; dequant
// divisor N/16. Approximate orthogonal projection inverts that scale.
extern "C" __global__ void r5_sparse_project(unsigned char* in,unsigned char* out,const unsigned* offsets,unsigned count,unsigned tail){
    unsigned b=blockIdx.x,t=threadIdx.x;if(b>=count)return;
    unsigned k=t/32,lane=t%32;
    constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
    int* a=reinterpret_cast<int*>(in+offsets[2*b]);
    int n=a[0],qi=a[1],u=scan[k]%32,v=scan[k]/32;
    const unsigned char* src=reinterpret_cast<const unsigned char*>(a+20);
    const unsigned char* pred=src+n*n;
    long long sum=0;
    for(unsigned i=lane;i<unsigned(n*n);i+=32){
        int x=i%n,y=i/n;
        int bx=u?co((2*x+1)*u*64/n):co(32);
        int by=v?co((2*y+1)*v*64/n):co(32);
        sum+=static_cast<long long>(int(src[i])-int(pred[i]))*bx*by;
    }
    for(int step=16;step;step>>=1)sum+=__shfl_down_sync(0xffffffff,sum,step);
    __shared__ int q[16];
    if(!lane){
        long long num=sum*256*(n/16),den=static_cast<long long>(n)*n*4096*4096*(k?AC[qi]:DC[qi]);
        long long level=num>=0?(num+den/2)/den:-((-num+den/2)/den);
        int cap=k?63:1023;
        q[k]=int(level<-cap?-cap:level>cap?cap:level);
        a[4+k]=q[k];
    }
    __syncthreads();
    if(!t){
        int eob=0;for(int i=0;i<16;++i)if(q[i])eob=i+1;
        a[3]=eob;
        // Tail: ordinal, canonical EOB and 16 signed coefficients.
        int* rec=reinterpret_cast<int*>(out+tail+b*72);
        rec[0]=a[2];rec[1]=eob;for(int i=0;i<16;++i)rec[2+i]=q[i];
    }
}

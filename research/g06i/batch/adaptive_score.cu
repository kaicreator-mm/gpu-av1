// Compact sparse AC group: 2 header ints (size, qindex), 16 int
// coefficients per candidate, then shared source and prediction bytes.
// Output: ticket, arithmetic status, SSE, n*n reconstructed bytes.
// Each candidate is independent, but shares source/prediction transfer.
extern "C" __global__ void adaptive_score(const unsigned char* in,unsigned char* out,unsigned count){
    unsigned ticket=blockIdx.x;if(ticket>=count)return;
    const int* h=reinterpret_cast<const int*>(in);
    int size=h[0],qi=h[1],t=threadIdx.x,n=lg(size),tw=size<32?size:32;
    const int* coeff=h+2+16*ticket;
    const unsigned char* src=in+8+64*count;
    const unsigned char* pred=src+size*size;
    int* result=reinterpret_cast<int*>(out+ticket*(12+size*size));
    unsigned char* rec=reinterpret_cast<unsigned char*>(result+3);
    __shared__ int matrix[4096],errors[64],failure;
    int v[64];
    if(t==0){result[0]=ticket;result[1]=0;result[2]=-1;failure=0;}
    if(t<size){
        for(int j=0;j<size;++j)v[j]=0;
        for(int k=0;k<16;++k){int pos=sparse_scan[k],row=pos/32,col=pos%32;
            if(row==t)v[col]=dq(coeff[k],qi,size,row*tw+col);
        }
        int e=transform(v,n);errors[t]=e?1+t*4096+e:0;
        for(int j=0;j<size;++j)matrix[t*size+j]=clamp16(round2(v[j],rowshift(size)));
    }
    __syncthreads();
    if(t==0){for(int j=0;j<size;++j)if(errors[j]){failure=errors[j];break;}result[1]=failure;}
    __syncthreads();if(failure)return;
    int sse=0;
    if(t<size){
        for(int j=0;j<size;++j)v[j]=matrix[j*size+t];
        int e=transform(v,n);errors[t]=e?1+64*4096+t*4096+e:0;
        for(int j=0;j<size;++j){int i=j*size+t,z=pixel(pred[i],round2(v[j],4));rec[i]=z;int d=int(src[i])-z;sse+=d*d;}
    }
    __syncthreads();
    if(t==0){for(int j=0;j<size;++j)if(errors[j]){failure=errors[j];break;}result[1]=failure;}
    __syncthreads();if(failure)return;
    errors[t]=sse;__syncthreads();
    for(int k=32;k;k>>=1){if(t<k)errors[t]+=errors[t+k];__syncthreads();}
    if(t==0)result[2]=errors[0];
}

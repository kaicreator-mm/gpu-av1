// Compact sparse AC group: 2 header ints (size, qindex), 16 int
// coefficients per candidate, then shared source and prediction bytes.
// Output: ticket, arithmetic status, SSE, n*n reconstructed bytes.
// Each candidate is independent, but shares source/prediction transfer.
__device__ __forceinline__ void score_group(const unsigned char* in,unsigned char* out,unsigned count,unsigned ticket,unsigned identity,int* matrix,int* errors,int* fail,const unsigned char* resident=nullptr,unsigned source_stride=0,const unsigned char* ref=nullptr,unsigned ref_stride=0,unsigned char* resident_rec=nullptr){
    const int* h=reinterpret_cast<const int*>(in);
    int size=h[0],qi=h[1],t=threadIdx.x,n=lg(size),tw=size<32?size:32;
    const int* coeff=h+2+16*ticket;
    const unsigned char* src=in+8+64*count;
    const unsigned char* pred=resident?src:src+size*size;
    if(resident)src=resident;
    else source_stride=size;
    if(ref)pred=ref;else ref_stride=size;
    int* result=reinterpret_cast<int*>(out);
    unsigned char* rec=resident_rec?resident_rec:reinterpret_cast<unsigned char*>(result+3);
    int& failure=*fail;
    int v[64];
    if(t==0){result[0]=identity;result[1]=0;result[2]=-1;failure=0;}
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
        for(int j=0;j<size;++j){int i=j*size+t,z=pixel(pred[j*ref_stride+t],round2(v[j],4));rec[i]=z;int d=int(src[j*source_stride+t])-z;sse+=d*d;}
    }
    __syncthreads();
    if(t==0){for(int j=0;j<size;++j)if(errors[j]){failure=errors[j];break;}result[1]=failure;}
    __syncthreads();if(failure)return;
    errors[t]=sse;__syncthreads();
    for(int k=32;k;k>>=1){if(t<k)errors[t]+=errors[t+k];__syncthreads();}
    if(t==0)result[2]=errors[0];
}

// Preserve original compact ABI. New frontier ABI is an offset table
// with one entry per candidate, followed by shared per-plane groups.
extern "C" __global__ void adaptive_score(const unsigned char* in,unsigned char* out,unsigned count){
    unsigned t=blockIdx.x;if(t>=count)return;
    __shared__ int matrix[4096],errors[64],failure;
    score_group(in,out+t*(12+(*reinterpret_cast<const int*>(in))*(*reinterpret_cast<const int*>(in))),count,t,t,matrix,errors,&failure);
}
extern "C" __global__ void adaptive_frontier(const unsigned char* in,unsigned char* out,unsigned count){
    unsigned t=blockIdx.x;if(t>=count)return;
    const unsigned* h=reinterpret_cast<const unsigned*>(in)+4*t;
    const unsigned char* group=in+h[0];
    __shared__ int matrix[4096],errors[64],failure;
    // Output offset points directly at this candidate record.
    score_group(group,out+h[3],h[2],h[1],t,matrix,errors,&failure);
}

// Same arithmetic, distinct input layout: source pixels are frame-resident.
extern "C" __global__ void adaptive_resident(const unsigned char* in,unsigned char* out,unsigned count,const unsigned char* frame){
    unsigned t=blockIdx.x;if(t>=count)return;
    const unsigned* h=reinterpret_cast<const unsigned*>(in)+6*t;
    __shared__ int matrix[4096],errors[64],failure;
    score_group(in+h[0],out+h[3],h[2],h[1],t,matrix,errors,&failure,frame+h[4],h[5]);
}

// Both operands resident. Fixed 8-word candidate descriptor, shared
// coefficient group; separate packed 12-byte summaries and device recon.
extern "C" __global__ void adaptive_resident_pair(const unsigned char* in,unsigned char* summary,unsigned count,const unsigned char* source,const unsigned char* reference,unsigned char* recon){
    unsigned t=blockIdx.x;if(t>=count)return;
    const unsigned* h=reinterpret_cast<const unsigned*>(in)+8*t;
    __shared__ int matrix[4096],errors[64],failure;
    score_group(in+h[0],summary+12*t,h[2],h[1],t,matrix,errors,&failure,source+h[4],h[5],reference+h[6],h[7],recon+h[3]);
}
// One block per selected candidate; packed disjoint output regions.
extern "C" __global__ void adaptive_select_recon(const unsigned* desc,const unsigned char* recon,unsigned char* selected,unsigned count){
    unsigned i=blockIdx.x;if(i>=count)return;
    const unsigned* h=desc+3*i;
    for(unsigned j=threadIdx.x;j<h[2];j+=blockDim.x)selected[h[1]+j]=recon[h[0]+j];
}

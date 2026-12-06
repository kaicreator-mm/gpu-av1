// A02: exact sparse16 TX16/TX32 math shared by CUDA and host comparator.
// All 16 scan positions lie in rows 0..4. A zero vector has zero
// butterflies, no arithmetic failure and zero row-shifted output.
TAB int score_sparse_scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
template<int N> HD int sparse_score_row(const int* coeff,int qi,int row,int* dst){
    static_assert(N==16||N==32,"small transform");
    int v[N]={};bool nonzero=false;
    for(int k=0;k<16;++k){
        int pos=score_sparse_scan[k],col=pos%32;
        if(pos/32==row){v[col]=dq(coeff[k],qi,N,row*N+col);nonzero|=v[col]!=0;}
    }
    int e=nonzero?transform(v,N==16?4:5):0;
    for(int j=0;j<N;++j)dst[j]=clamp16(round2(v[j],2));
    return e?1+row*4096+e:0;
}
template<int N> HD int sparse_score_column(const int* matrix,int col,const unsigned char* src,
    unsigned stride,const unsigned char* pred,unsigned char* rec,int& sse){
    int v[N]={};
    for(int j=0;j<5;++j)v[j]=matrix[j*N+col];
    int e=transform(v,N==16?4:5);
    sse=0;
    for(int j=0;j<N;++j){
        int i=j*N+col,z=pixel(pred[i],round2(v[j],4));
        rec[i]=z;int d=int(src[j*stride+col])-z;sse+=d*d;
    }
    return e?1+64*4096+col*4096+e:0;
}
#ifdef __CUDACC__
// Exactly one full warp per candidate. All lanes execute every barrier
// and reduction; inactive TX16 columns contribute zero.
HD int score_warp_sum(int value){
    for(int k=16;k;k>>=1){
        int other;
        asm volatile("shfl.sync.bfly.b32 %0, %1, %2, 31, -1;" : "=r"(other) : "r"(value),"r"(k));
        value+=other;
    }
    return value;
}
template<int N> HD void small_score_group(const unsigned char* in,unsigned char* out,unsigned count,
    unsigned ticket,unsigned identity,int* matrix,int* errors,int* failure,
    const unsigned char* resident=nullptr,unsigned stride=0){
    int t=threadIdx.x;
    const int* h=reinterpret_cast<const int*>(in);
    const int* coeff=h+2+16*ticket;
    const unsigned char* src=in+8+64*count;
    const unsigned char* pred=resident?src:src+N*N;
    if(resident)src=resident;else stride=N;
    int* result=reinterpret_cast<int*>(out);auto rec=out+12;
    if(t==0){result[0]=identity;result[1]=0;result[2]=-1;*failure=0;}
    if(t<5)errors[t]=sparse_score_row<N>(coeff,h[1],t,matrix+t*N);
    __syncthreads();
    if(t==0){for(int j=0;j<5;++j)if(errors[j]){*failure=errors[j];break;}result[1]=*failure;}
    __syncthreads();if(*failure)return;
    int sse=0;
    if(t<N)errors[t]=sparse_score_column<N>(matrix,t,src,stride,pred,rec,sse);
    __syncthreads();
    if(t==0){for(int j=0;j<N;++j)if(errors[j]){*failure=errors[j];break;}result[1]=*failure;}
    __syncthreads();if(*failure)return;
    int total=score_warp_sum(sse);
    if(t==0)result[2]=total;
}
HD void small_score_dispatch(const unsigned char* in,unsigned char* out,unsigned count,unsigned ticket,
    unsigned identity,int* matrix,int* errors,int* failure,const unsigned char* resident=nullptr,unsigned stride=0){
    int n=*reinterpret_cast<const int*>(in);
    if(n==16)small_score_group<16>(in,out,count,ticket,identity,matrix,errors,failure,resident,stride);
    else if(n==32)small_score_group<32>(in,out,count,ticket,identity,matrix,errors,failure,resident,stride);
    else if(threadIdx.x==0){auto result=reinterpret_cast<int*>(out);result[0]=-1;result[1]=-1;result[2]=-1;}
}
extern "C" __global__ void adaptive_score_small(const unsigned char* in,unsigned char* out,unsigned count){
    unsigned t=blockIdx.x;if(t>=count)return;
    int n=*reinterpret_cast<const int*>(in);
    __shared__ int matrix[5*32],errors[32],failure;
    small_score_dispatch(in,out+t*(12+n*n),count,t,t,matrix,errors,&failure);
}
extern "C" __global__ void adaptive_frontier_small(const unsigned char* in,unsigned char* out,unsigned count){
    unsigned t=blockIdx.x;if(t>=count)return;
    const unsigned* h=reinterpret_cast<const unsigned*>(in)+4*t;
    __shared__ int matrix[5*32],errors[32],failure;
    small_score_dispatch(in+h[0],out+h[3],h[2],h[1],t,matrix,errors,&failure);
}
extern "C" __global__ void adaptive_resident_small(const unsigned char* in,unsigned char* out,unsigned count,const unsigned char* frame){
    unsigned t=blockIdx.x;if(t>=count)return;
    const unsigned* h=reinterpret_cast<const unsigned*>(in)+6*t;
    __shared__ int matrix[5*32],errors[32],failure;
    small_score_dispatch(in+h[0],out+h[3],h[2],h[1],t,matrix,errors,&failure,frame+h[4],h[5]);
}
#endif

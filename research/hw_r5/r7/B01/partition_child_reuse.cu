// Exact integer search: score four 32x32 YUV420 quadrants once and
// derive each 64x64 score by addition. Same nonzero even vectors and tie key.
// Launch one block per (SB, quadrant, candidate), blockDim=128. Scratch
// 4*289*chunk_sb ints; final output identical five-leaf row layout.
extern "C" __global__ void r7_partition_score_children(const unsigned char* src,const unsigned char* ref,int* scores,int w,int h,int first_sb){
    int k=blockIdx.x%289,leaf=blockIdx.x/289,sb=first_sb+leaf/4,part=leaf%4;
    int x=64*(sb%(w/64))+32*(part%2),y=64*(sb/(w/64))+32*(part/2);
    int dx=2*(k%17)-16,dy=2*(k/17)-16;
    if((!dx&&!dy)||x+dx<0||y+dy<0||x+dx+32>w||y+dy+32>h){
        if(threadIdx.x==0)scores[blockIdx.x]=-1;
        return;
    }
    __shared__ int sums[128];int e=0;
    for(int i=threadIdx.x;i<1536;i+=128){
        int p=i<1024?0:i<1280?1:2,scale=p?2:1,pn=32/scale,pw=w/scale;
        int j=i-(p==0?0:p==1?1024:1280),off=p?w*h+(p-1)*w*h/4:0;
        int a=off+(y/scale+j/pn)*pw+x/scale+j%pn;
        int b=off+((y+dy)/scale+j/pn)*pw+(x+dx)/scale+j%pn;
        int d=int(src[a])-int(ref[b]);e+=d*d;
    }
    sums[threadIdx.x]=e;__syncthreads();
    for(int s=64;s;s>>=1){if(threadIdx.x<s)sums[threadIdx.x]+=sums[threadIdx.x+s];__syncthreads();}
    if(threadIdx.x==0)scores[blockIdx.x]=sums[0];
}
__device__ static int r7_abs(int x){return x<0?-x:x;}
extern "C" __global__ void r7_partition_reduce_children(const int* scores,int* out,int first_sb){
    int leaf=blockIdx.x,sb=leaf/5,part=leaf%5,best=-1,bx=0,by=0;
    for(int k=0;k<289;++k){
        int e=0;
        if(part)e=scores[(sb*4+part-1)*289+k];
        else for(int j=0;j<4;++j){int v=scores[(sb*4+j)*289+k];if(v<0){e=-1;break;}e+=v;}
        if(e<0)continue;
        int dx=2*(k%17)-16,dy=2*(k/17)-16,d=r7_abs(dx)+r7_abs(dy),b=r7_abs(bx)+r7_abs(by);
        if(best<0||e<best||(e==best&&(d<b||(d==b&&(dy<by||(dy==by&&dx<bx)))))){best=e;bx=dx;by=dy;}
    }
    int i=3*(5*first_sb+leaf);out[i]=8*by;out[i+1]=8*bx;out[i+2]=best;
}

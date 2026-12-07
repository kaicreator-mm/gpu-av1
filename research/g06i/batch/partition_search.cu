// Full even-integer, nonzero YUV420 search; same padded domain as CPU.
// Each SB has one 64x64 and four 32x32 leaf searches. No causal RDO state.
extern "C" __global__ void partition_score16(const unsigned char* src,const unsigned char* ref,int* scores,int w,int h,int first){
    int k=blockIdx.x%289, leaf=first+blockIdx.x/289,sb=leaf/5,part=leaf%5;
    int n=part?32:64,x=64*(sb%(w/64))+(part?32*((part-1)%2):0),
        y=64*(sb/(w/64))+(part?32*((part-1)/2):0);
    int dx=2*(k%17)-16,dy=2*(k/17)-16;
    if((!dx&&!dy)||x+dx<0||y+dy<0||x+dx+n>w||y+dy+n>h){
        if(threadIdx.x==0)scores[blockIdx.x]=-1;return;
    }
    __shared__ int sums[128];int e=0,nn=n*n;
    for(int i=threadIdx.x;i<nn*3/2;i+=128){
        int p=i<nn?0:i<nn*5/4?1:2,scale=p?2:1,pn=n/scale,pw=w/scale,
            j=i-(p==0?0:p==1?nn:nn*5/4),off=p?w*h+(p-1)*w*h/4:0;
        int a=off+(y/scale+j/pn)*pw+x/scale+j%pn;
        int b=off+((y+dy)/scale+j/pn)*pw+(x+dx)/scale+j%pn;
        int d=int(src[a])-int(ref[b]);e+=d*d;
    }
    sums[threadIdx.x]=e;__syncthreads();
    for(int s=64;s;s>>=1){if(threadIdx.x<s)sums[threadIdx.x]+=sums[threadIdx.x+s];__syncthreads();}
    if(threadIdx.x==0)scores[blockIdx.x]=sums[0];
}
extern "C" __global__ void partition_reduce16(const int* scores,int* out,int first){
    int leaf=blockIdx.x,best=-1,bx=0,by=0;
    for(int k=0;k<289;k++){
        int e=scores[leaf*289+k];if(e<0)continue;
        int dx=2*(k%17)-16,dy=2*(k/17)-16,d=mag(dx)+mag(dy),b=mag(bx)+mag(by);
        if(best<0||e<best||(e==best&&(d<b||(d==b&&(dy<by||(dy==by&&dx<bx)))))){best=e;bx=dx;by=dy;}
    }
    out[3*(first+leaf)]=8*by;out[3*(first+leaf)+1]=8*bx;out[3*(first+leaf)+2]=best;
}

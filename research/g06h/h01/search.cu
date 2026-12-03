// One candidate per block, bounded score array, no per-pixel intermediate.
// 128 threads, 512 bytes shared per block. Int32 per-thread and block
// accumulation safe: full 6144*65025 = 399513600; use int64 output/reduction.
extern "C" __global__ void score(const unsigned char* src,const unsigned char* ref,
    long long* scores,int w,int h,int radius){
    int side=radius+1,slots=side*side,k=blockIdx.x%slots,sb=blockIdx.x/slots;
    int dx=2*(k%side)-radius,dy=2*(k/side)-radius;
    int x=64*(sb%(w/64)),y=64*(sb/(w/64));
    if(x+dx<0||y+dy<0||x+dx+64>w||y+dy+64>h){
        if(threadIdx.x==0)scores[blockIdx.x]=-1;return;
    }
    __shared__ int sums[128];
    int e=0;
    for(int i=threadIdx.x;i<6144;i+=128){
        int p=i<4096?0:i<5120?1:2;
        int k2=i-(p==0?0:p==1?4096:5120),s=p?2:1,n=64/s,stride=w/s;
        int off=p?w*h+(p-1)*w*h/4:0;
        int xx=k2%n,yy=k2/n;
        int a=off+(y/s+yy)*stride+x/s+xx;
        int b=off+((y+dy)/s+yy)*stride+(x+dx)/s+xx;
        int d=int(src[a])-int(ref[b]);e+=d*d;
    }
    sums[threadIdx.x]=e;__syncthreads();
    for(int step=64;step;step>>=1){
        if(threadIdx.x<step)sums[threadIdx.x]+=sums[threadIdx.x+step];__syncthreads();
    }
    if(threadIdx.x==0)scores[blockIdx.x]=sums[0];
}
__device__ int mag(int x){return x<0?-x:x;}
extern "C" __global__ void reduce(const long long* scores,long long* out,int radius){
    int sb=blockIdx.x,side=radius+1,slots=side*side;
    long long z=-1,best=-1,count=0;int bx=0,by=0;
    for(int k=0;k<slots;++k){
        long long e=scores[sb*slots+k];if(e<0)continue;
        ++count;int dx=2*(k%side)-radius,dy=2*(k/side)-radius;
        if(dx==0&&dy==0){z=e;continue;}
        int d=mag(dx)+mag(dy),b=mag(bx)+mag(by);
        if(best<0||e<best||(e==best&&(d<b||(d==b&&(dy<by||(dy==by&&dx<bx)))))){
            best=e;bx=dx;by=dy;
        }
    }
    long long* o=out+6*sb;
    o[0]=z;o[1]=best>=0;o[2]=bx;o[3]=by;o[4]=best;o[5]=count;
}

// E01 exact staged square DCT_DCT arithmetic, AV1 release 4f2ff41559ab4ac241d1957a17e1f1c2814e26d2.
// 08.decoding.process.md 4268ff, 4489ff, 4600-4817, 5091-5176; 04 conventions Round2.
// Integer-only. Native comparator and CUDA path share normative stage code; NOT independent oracle.
#ifdef __CUDACC__
#define HD __device__ __forceinline__
#define TAB __device__ __constant__
#else
#define HD inline
#define TAB static constexpr
#endif
using i64=long long;
TAB int COS[65]={4096,4095,4091,4085,4076,4065,4052,4036,4017,3996,3973,3948,3920,3889,3857,3822,3784,3745,3703,3659,3612,3564,3513,3461,3406,3349,3290,3229,3166,3102,3035,2967,2896,2824,2751,2675,2598,2520,2440,2359,2276,2191,2106,2019,1931,1842,1751,1660,1567,1474,1380,1285,1189,1092,995,897,799,700,601,501,401,301,201,101,0};
TAB int DC[256]={4,8,8,9,10,11,12,12,13,14,15,16,17,18,19,19,20,21,22,23,24,25,26,26,27,28,29,30,31,32,32,33,34,35,36,37,38,38,39,40,41,42,43,43,44,45,46,47,48,48,49,50,51,52,53,53,54,55,56,57,57,58,59,60,61,62,62,63,64,65,66,66,67,68,69,70,70,71,72,73,74,74,75,76,77,78,78,79,80,81,81,82,83,84,85,85,87,88,90,92,93,95,96,98,99,101,102,104,105,107,108,110,111,113,114,116,117,118,120,121,123,125,127,129,131,134,136,138,140,142,144,146,148,150,152,154,156,158,161,164,166,169,172,174,177,180,182,185,187,190,192,195,199,202,205,208,211,214,217,220,223,226,230,233,237,240,243,247,250,253,257,261,265,269,272,276,280,284,288,292,296,300,304,309,313,317,322,326,330,335,340,344,349,354,359,364,369,374,379,384,389,395,400,406,411,417,423,429,435,441,447,454,461,467,475,482,489,497,505,513,522,530,539,549,559,569,579,590,602,614,626,640,654,668,684,700,717,736,755,775,796,819,843,869,896,925,955,988,1022,1058,1098,1139,1184,1232,1282,1336};
TAB int AC[256]={4,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80,81,82,83,84,85,86,87,88,89,90,91,92,93,94,95,96,97,98,99,100,101,102,104,106,108,110,112,114,116,118,120,122,124,126,128,130,132,134,136,138,140,142,144,146,148,150,152,155,158,161,164,167,170,173,176,179,182,185,188,191,194,197,200,203,207,211,215,219,223,227,231,235,239,243,247,251,255,260,265,270,275,280,285,290,295,300,305,311,317,323,329,335,341,347,353,359,366,373,380,387,394,401,408,416,424,432,440,448,456,465,474,483,492,501,510,520,530,540,550,560,571,582,593,604,615,627,639,651,663,676,689,702,715,729,743,757,771,786,801,816,832,848,864,881,898,915,933,951,969,988,1007,1026,1046,1066,1087,1108,1129,1151,1173,1196,1219,1243,1267,1292,1317,1343,1369,1396,1423,1451,1479,1508,1537,1567,1597,1628,1660,1692,1725,1759,1793,1828};
constexpr int IN=5123,OUT=9218;
HD int clamp16(i64 v){return v<-32768?-32768:v>32767?32767:int(v);}
HD int round2(i64 v,int s){if(!s)return int(v);i64 a=v+(1LL<<(s-1)),d=1LL<<s;return int(a>=0?a/d:-((-a+d-1)/d));}
HD int brev(int n,int x){int v=0;for(int i=0;i<n;i++){v=(v<<1)|(x&1);x>>=1;}return v;}
HD int co(int x){x&=255;return x<=64?COS[x]:x<=128?-COS[128-x]:x<=192?-COS[x-128]:COS[256-x];}
HD void butterfly(int*t,int a,int b,int angle,int flip,int stage,int op,int&err){
 int c=co(angle),s=co(angle-64),x=round2(i64(t[a])*c-i64(t[b])*s,12),y=round2(i64(t[a])*s+i64(t[b])*c,12);
 if(x<-32768||x>32767){if(!err)err=stage*128+op*2+1;}
 if(y<-32768||y>32767){if(!err)err=stage*128+op*2+2;}
 // Invalid vector is never published. Stop arithmetic via bounded values to avoid overflow.
 t[a]=clamp16(flip?y:x);t[b]=clamp16(flip?x:y);
}
HD void had(int*t,int a,int b,int flip){if(flip){int z=a;a=b;b=z;}int x=t[a],y=t[b];t[a]=clamp16(i64(x)+y);t[b]=clamp16(i64(x)-y);}
HD int transform(int*t,int n){
 int m=1<<n;for(int i=0;i<m;i++){int j=brev(n,i);if(i<j){int z=t[i];t[i]=t[j];t[j]=z;}}
 int e=0;
#define B(a,b,c,f,s,o) butterfly(t,a,b,c,f,s,o,e)
#define H(a,b,f) had(t,a,b,f)
 if(n==6)for(int i=0;i<16;i++)B(32+i,63-i,63-4*brev(4,i),0,2,i);
 if(n>=5)for(int i=0;i<8;i++)B(16+i,31-i,6+(brev(3,7-i)<<3),0,3,i);
 if(n==6)for(int i=0;i<16;i++)H(32+2*i,33+2*i,i&1);
 if(n>=4)for(int i=0;i<4;i++)B(8+i,15-i,12+(brev(2,3-i)<<4),0,5,i);
 if(n>=5)for(int i=0;i<8;i++)H(16+2*i,17+2*i,i&1);
 if(n==6)for(int i=0;i<4;i++)for(int j=0;j<2;j++)B(62-4*i-j,33+4*i+j,60-16*brev(2,i)+64*j,1,7,i*2+j);
 if(n>=3)for(int i=0;i<2;i++)B(4+i,7-i,56-32*i,0,8,i);
 if(n>=4)for(int i=0;i<4;i++)H(8+2*i,9+2*i,i&1);
 if(n>=5)for(int i=0;i<2;i++)for(int j=0;j<2;j++)B(30-4*i-j,17+4*i+j,24+(j<<6)+((1-i)<<5),1,10,i*2+j);
 if(n==6)for(int i=0;i<8;i++)for(int j=0;j<2;j++)H(32+4*i+j,35+4*i-j,i&1);
 for(int i=0;i<2;i++)B(2*i,2*i+1,32+16*i,1-i,12,i);
 if(n>=3)for(int i=0;i<2;i++)H(4+2*i,5+2*i,i);
 if(n>=4)for(int i=0;i<2;i++)B(14-i,9+i,48+64*i,1,14,i);
 if(n>=5)for(int i=0;i<4;i++)for(int j=0;j<2;j++)H(16+4*i+j,19+4*i-j,i&1);
 if(n==6)for(int i=0;i<2;i++)for(int j=0;j<4;j++)B(61-8*i-j,34+8*i+j,56-i*32+(j>>1)*64,1,16,i*4+j);
 for(int i=0;i<2;i++)H(i,3-i,0);
 if(n>=3)B(6,5,32,1,18,0);
 if(n>=4)for(int i=0;i<2;i++)for(int j=0;j<2;j++)H(8+4*i+j,11+4*i-j,i);
 if(n>=5)for(int i=0;i<4;i++)B(29-i,18+i,48+(i>>1)*64,1,20,i);
 if(n==6)for(int i=0;i<4;i++)for(int j=0;j<4;j++)H(32+8*i+j,39+8*i-j,i&1);
 if(n>=3)for(int i=0;i<4;i++)H(i,7-i,0);
 if(n>=4)for(int i=0;i<2;i++)B(13-i,10+i,32,1,23,i);
 if(n>=5)for(int i=0;i<2;i++)for(int j=0;j<4;j++)H(16+8*i+j,23+8*i-j,i);
 if(n==6)for(int i=0;i<8;i++)B(59-i,36+i,i<4?48:112,1,25,i);
 if(n>=4)for(int i=0;i<8;i++)H(i,15-i,0);
 if(n>=5)for(int i=0;i<4;i++)B(27-i,20+i,32,1,27,i);
 if(n==6)for(int i=0;i<8;i++){H(32+i,47-i,0);H(48+i,63-i,1);}
 if(n>=5)for(int i=0;i<16;i++)H(i,31-i,0);
 if(n==6)for(int i=0;i<8;i++)B(55-i,40+i,32,1,30,i);
 if(n==6)for(int i=0;i<32;i++)H(i,63-i,0);
#undef B
#undef H
 return e;
}
HD int dq(int q,int qi,int size,int pos){i64 p=i64(q)*(pos?AC[qi]:DC[qi]);i64 a=(p<0?-p:p)&0xffffffLL;return clamp16((p<0?-1:1)*(a/(size==64?4:size==32?2:1)));}
HD int lg(int n){int x=0;while(n>1){n>>=1;x++;}return x;}
HD int rowshift(int n){return n==4?0:n==8?1:2;}
HD int pixel(int p,int r){int z=p+r;return z<0?0:z>255?255:z;}
#ifdef __CUDACC__
extern "C" __global__ void inverse_blocks(const int*in,int*out,unsigned count){
 unsigned b=blockIdx.x;if(b>=count)return;int t=threadIdx.x;const int*a=in+b*IN;int*o=out+b*OUT;
 int size=a[0],qi=a[1],n=lg(size),tw=size<32?size:32;
 __shared__ int matrix[4096],errors[64],failure;
 int local[64];int e=0;
 if(t==0){o[0]=a[2];o[1]=0;failure=0;}
 if(t<size){
  for(int j=0;j<size;j++){int p=t*tw+j;int v=t<tw&&j<tw?dq(a[3+p],qi,size,p):0;local[j]=v;if(t<tw&&j<tw)o[2+p]=v;}
  e=transform(local,n);errors[t]=e?1+t*4096+e:0;
  for(int j=0;j<size;j++)matrix[t*size+j]=clamp16(round2(local[j],rowshift(size)));
 }
 __syncthreads();
 if(t==0){for(int i=0;i<size;i++)if(errors[i]){failure=errors[i];break;}o[1]=failure;}
 __syncthreads();if(failure)return;
 if(t<size){for(int i=0;i<size;i++)local[i]=matrix[i*size+t];e=transform(local,n);errors[t]=e?1+64*4096+t*4096+e:0;
  for(int i=0;i<size;i++){int z=round2(local[i],4),p=i*size+t;o[1026+p]=z;o[5122+p]=pixel(a[1027+p],z);}
 }
 __syncthreads();if(t==0){for(int i=0;i<size;i++)if(errors[i]){o[1]=errors[i];break;}}
}
#else
#include <omp.h>
#include <sched.h>
// Shared exact block implementation; execution policy is independent.
static void inverse_one(const int*in,int*out,unsigned b){
 const int*a=in+b*IN;int*o=out+b*OUT;int size=a[0],qi=a[1],n=lg(size),tw=size<32?size:32;
 int m[4096],v[64];o[0]=a[2];o[1]=0;
 for(int i=0;i<size;i++){for(int j=0;j<size;j++){int p=i*tw+j;v[j]=i<tw&&j<tw?dq(a[3+p],qi,size,p):0;if(i<tw&&j<tw)o[2+p]=v[j];}
 int e=transform(v,n);if(e){o[1]=1+i*4096+e;break;}for(int j=0;j<size;j++)m[i*size+j]=clamp16(round2(v[j],rowshift(size)));}
 if(o[1])return;
 for(int j=0;j<size;j++){for(int i=0;i<size;i++)v[i]=m[i*size+j];int e=transform(v,n);if(e){o[1]=1+64*4096+j*4096+e;break;}for(int i=0;i<size;i++){int z=round2(v[i],4),p=i*size+j;o[1026+p]=z;o[5122+p]=pixel(a[1027+p],z);}}
}
extern "C" int inverse_native_on_cpu(const int*in,int*out,unsigned count,int cpu){
 if(!count||count>2||cpu<0||sched_getcpu()!=cpu)return 1;
 for(unsigned b=0;b<count;b++)inverse_one(in,out,b);
 return sched_getcpu()!=cpu;
}
extern "C" int inverse_native(const int*in,int*out,unsigned count,int threads){
 if(!count||count>128||threads<1||threads>16)return 1;
 int bad=0;omp_set_dynamic(0);
 #pragma omp parallel num_threads(threads) reduction(|:bad)
 {
 if(omp_get_num_threads()!=threads||sched_getcpu()!=omp_get_thread_num())bad|=1;
 #pragma omp for schedule(static)
 for(unsigned b=0;b<count;b++){
 inverse_one(in,out,b);
 }
 }
 return bad;
}
#endif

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

// Wide coarse search has the same 17x17 grid as the original kernel.
extern "C" __global__ void coarse32(const unsigned char* src,const unsigned char* ref,
    long long* scores,int w,int h,int radius){
    int k=blockIdx.x%289,sb=blockIdx.x/289;
    int dx=4*(k%17)-32,dy=4*(k/17)-32;
    int x=64*(sb%(w/64)),y=64*(sb/(w/64));
    if(radius!=32||x+dx<0||y+dy<0||x+dx+64>w||y+dy+64>h){
        if(threadIdx.x==0)scores[blockIdx.x]=-1;return;
    }
    __shared__ int sums[128];int e=0;
    for(int i=threadIdx.x;i<6144;i+=128){
        int p=i<4096?0:i<5120?1:2,k2=i-(p==0?0:p==1?4096:5120),s=p?2:1,n=64/s,stride=w/s;
        int off=p?w*h+(p-1)*w*h/4:0,xx=k2%n,yy=k2/n;
        int a=off+(y/s+yy)*stride+x/s+xx,b=off+((y+dy)/s+yy)*stride+(x+dx)/s+xx;
        int d=int(src[a])-int(ref[b]);e+=d*d;
    }
    sums[threadIdx.x]=e;__syncthreads();
    for(int step=64;step;step>>=1){if(threadIdx.x<step)sums[threadIdx.x]+=sums[threadIdx.x+step];__syncthreads();}
    if(threadIdx.x==0)scores[blockIdx.x]=sums[0];
}
extern "C" __global__ void coarse_reduce32(const long long* scores,long long* out,int radius){
    int sb=blockIdx.x;long long z=-1,best=-1,count=0;int bx=0,by=0;
    for(int k=0;k<289;++k){
        long long e=scores[sb*289+k];if(e<0)continue;++count;
        int dx=4*(k%17)-32,dy=4*(k/17)-32;
        if(!dx&&!dy){z=e;continue;}
        int d=mag(dx)+mag(dy),b=mag(bx)+mag(by);
        if(best<0||e<best||(e==best&&(d<b||(d==b&&(dy<by||(dy==by&&dx<bx)))))){
            best=e;bx=dx;by=dy;
        }
    }
    long long* o=out+6*sb;o[0]=z;o[1]=best>=0;o[2]=bx;o[3]=by;o[4]=best;o[5]=count;
}
// One SB per block, 128 lanes, eight fine candidates. No extra frame allocation.
extern "C" __global__ void fine32(const unsigned char* src,const unsigned char* ref,long long* out,int w,int h){
    int sb=blockIdx.x,x=64*(sb%(w/64)),y=64*(sb/(w/64));
    long long* o=out+6*sb;int cx=int(o[2]),cy=int(o[3]);
    __shared__ int sums[128],bx,by,best;
    if(threadIdx.x==0){bx=cx;by=cy;best=int(o[4]);}__syncthreads();
    for(int j=-2;j<=2;j+=2)for(int i=-2;i<=2;i+=2){
        int dx=cx+i,dy=cy+j;
        if((!i&&!j)||(!dx&&!dy)||mag(dx)>32||mag(dy)>32||x+dx<0||y+dy<0||x+dx+64>w||y+dy+64>h)continue;
        int e=0;
        for(int k=threadIdx.x;k<6144;k+=128){
            int p=k<4096?0:k<5120?1:2,k2=k-(p==0?0:p==1?4096:5120),s=p?2:1,n=64/s,stride=w/s;
            int off=p?w*h+(p-1)*w*h/4:0,xx=k2%n,yy=k2/n;
            int a=off+(y/s+yy)*stride+x/s+xx,b=off+((y+dy)/s+yy)*stride+(x+dx)/s+xx;
            int d=int(src[a])-int(ref[b]);e+=d*d;
        }
        sums[threadIdx.x]=e;__syncthreads();
        for(int step=64;step;step>>=1){if(threadIdx.x<step)sums[threadIdx.x]+=sums[threadIdx.x+step];__syncthreads();}
        if(threadIdx.x==0){
            int e=sums[0],d=mag(dx)+mag(dy),b=mag(bx)+mag(by);
            if(e<best||(e==best&&(d<b||(d==b&&(dy<by||(dy==by&&dx<bx)))))){best=e;bx=dx;by=dy;}
        }__syncthreads();
    }
    if(threadIdx.x==0){o[2]=bx;o[3]=by;o[4]=best;}
}

// A03: same all-plane integer SSE and lexicographic motion search.
// Shared host/device arithmetic; no candidate removal or new search strategy.
#ifdef __CUDACC__
#define MW __device__ __forceinline__
#else
#define MW inline
#endif
namespace motion_warp {
MW int ab(int x){return x<0?-x:x;}
MW bool legal(int x,int y,int dx,int dy,int w,int h){
    return x+dx>=0&&y+dy>=0&&x+dx+64<=w&&y+dy+64<=h;
}
template<int L> MW int partial(const unsigned char* src,const unsigned char* ref,
    int w,int h,int x,int y,int dx,int dy,int lane){
    int e=0;
    for(int p=0;p<3;++p){
        int s=p?2:1,n=64/s,stride=w/s,off=p?w*h+(p-1)*w*h/4:0;
        const auto a=src+off+(y/s)*stride+x/s;
        const auto b=ref+off+((y+dy)/s)*stride+(x+dx)/s;
        for(int i=lane;i<n*n;i+=L){
            int j=(i/n)*stride+i%n,d=int(a[j])-int(b[j]);e+=d*d;
        }
    }
    return e;
}
// e <= 399513600; tie fields hold Manhattan distance 0..64,
// dy and dx -32..32. Exact lexicographic order, 50-bit key.
constexpr unsigned long long invalid=~0ULL;
MW unsigned long long key(int e,int dx,int dy){
    return (static_cast<unsigned long long>(e)<<21)|
        (static_cast<unsigned long long>(ab(dx)+ab(dy))<<14)|
        (static_cast<unsigned long long>(dy+32)<<7)|static_cast<unsigned>(dx+32);
}
MW void write(long long* o,long long zero,unsigned long long best,int count){
    o[0]=zero;o[1]=best!=invalid;o[2]=best==invalid?0:int(best&127)-32;
    o[3]=best==invalid?0:int((best>>7)&127)-32;
    o[4]=best==invalid?-1:static_cast<long long>(best>>21);o[5]=count;
}
#ifdef __CUDACC__
MW unsigned shfl(unsigned v,int k){
    unsigned o;asm volatile("shfl.sync.bfly.b32 %0, %1, %2, 31, -1;" : "=r"(o):"r"(v),"r"(k));return o;
}
MW int sum(int v){for(int k=16;k;k>>=1)v+=int(shfl(unsigned(v),k));return v;}
MW unsigned long long minimum(unsigned long long v){
    for(int k=16;k;k>>=1){
        unsigned lo=shfl(unsigned(v),k),hi=shfl(unsigned(v>>32),k);
        auto other=(static_cast<unsigned long long>(hi)<<32)|lo;
        if(other<v)v=other;
    }
    return v;
}
MW void score_block(const unsigned char* src,const unsigned char* ref,long long* scores,int w,int h,int radius,int step){
    int k=blockIdx.x%289,sb=blockIdx.x/289,dx=step*(k%17)-radius,dy=step*(k/17)-radius;
    int x=64*(sb%(w/64)),y=64*(sb/(w/64)),t=threadIdx.x;
    if(!legal(x,y,dx,dy,w,h)){if(t==0)scores[blockIdx.x]=-1;return;}
    __shared__ int sums[4];
    int e=sum(partial<128>(src,ref,w,h,x,y,dx,dy,t));
    if(!(t&31))sums[t>>5]=e;
    __syncthreads();
    if(t==0)scores[blockIdx.x]=sums[0]+sums[1]+sums[2]+sums[3];
}
MW void reduce_block(const long long* scores,long long* out,int radius,int step){
    int t=threadIdx.x,sb=blockIdx.x,count=0;
    auto best=invalid;auto row=scores+sb*289;
    for(int k=t;k<289;k+=32){
        auto e=row[k];if(e<0)continue;
        ++count;if(k==144)continue;
        auto v=key(int(e),step*(k%17)-radius,step*(k/17)-radius);
        if(v<best)best=v;
    }
    count=sum(count);best=minimum(best);
    if(t==0)write(out+sb*6,row[144],best,count);
}
#endif
}
#ifdef __CUDACC__
extern "C" __global__ void score_warp(const unsigned char* src,const unsigned char* ref,long long* scores,int w,int h,int radius){
    motion_warp::score_block(src,ref,scores,w,h,radius,2);
}
extern "C" __global__ void coarse32_warp(const unsigned char* src,const unsigned char* ref,long long* scores,int w,int h,int radius){
    motion_warp::score_block(src,ref,scores,w,h,radius,4);
}
extern "C" __global__ void reduce_warp(const long long* scores,long long* out,int radius){
    motion_warp::reduce_block(scores,out,radius,2);
}
extern "C" __global__ void coarse_reduce32_warp(const long long* scores,long long* out,int radius){
    motion_warp::reduce_block(scores,out,radius,4);
}
extern "C" __global__ void fine32_warp(const unsigned char* src,const unsigned char* ref,long long* out,int w,int h){
    using namespace motion_warp;
    int sb=blockIdx.x,x=64*(sb%(w/64)),y=64*(sb/(w/64)),t=threadIdx.x,lane=t&31,warp=t>>5;
    long long* o=out+sb*6;int cx=int(o[2]),cy=int(o[3]);
    __shared__ unsigned long long keys[4];
    auto best=invalid;
    // Each warp evaluates up to two of the eight fine positions.
    for(int k=warp;k<8;k+=4){
        int pos=k+(k>=4),dx=cx+2*(pos%3)-2,dy=cy+2*(pos/3)-2;
        if((dx||dy)&&ab(dx)<=32&&ab(dy)<=32&&legal(x,y,dx,dy,w,h)){
            int e=sum(partial<32>(src,ref,w,h,x,y,dx,dy,lane));
            auto v=key(e,dx,dy);if(v<best)best=v;
        }
    }
    if(lane==0)keys[warp]=best;
    __syncthreads();
    if(t==0){
        best=key(int(o[4]),cx,cy);
        for(int k=0;k<4;++k)if(keys[k]<best)best=keys[k];
        write(o,o[0],best,int(o[5]));
    }
}
#endif
#undef MW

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

// Shared exact interpolation arithmetic for host and CUDA.
#ifndef GPU_AV1_SUBPEL_MATH_H
#define GPU_AV1_SUBPEL_MATH_H
#ifdef __CUDACC__
#define FRAC_FN __device__ __forceinline__
#define FRAC_TABLE __device__ __constant__
#else
#define FRAC_FN inline
#define FRAC_TABLE inline constexpr
#endif
namespace frac {
FRAC_TABLE int taps[16][8]={
 {0,0,0,128,0,0,0,0},{0,2,-6,126,8,-2,0,0},
 {0,2,-10,122,18,-4,0,0},{0,2,-12,116,28,-8,2,0},
 {0,2,-14,110,38,-10,2,0},{0,2,-14,102,48,-12,2,0},
 {0,2,-16,94,58,-12,2,0},{0,2,-14,84,66,-12,2,0},
 {0,2,-14,76,76,-14,2,0},{0,2,-12,66,84,-14,2,0},
 {0,2,-12,58,94,-16,2,0},{0,2,-12,48,102,-14,2,0},
 {0,2,-10,38,110,-14,2,0},{0,2,-8,28,116,-12,2,0},
 {0,0,-4,18,122,-10,2,0},{0,0,-2,8,126,-6,2,0}
};
FRAC_FN int floor_div(int v,int d){return v>=0?v/d:-((-v+d-1)/d);}
FRAC_FN int round2(int v,int n){return floor_div(v+(1<<(n-1)),1<<n);}
FRAC_FN int clip(int v,int hi){return v<0?0:v>hi?hi:v;}
FRAC_FN int horizontal(const unsigned char* row,int w,int x,int phase){
    int sum=0;
    for(int k=0;k<8;++k)if(taps[phase][k])sum+=taps[phase][k]*row[clip(x+k-3,w-1)];
    return round2(sum,3);
}
FRAC_FN unsigned char vertical(const int* temp,int stride,int phase){
    int sum=0;
    for(int k=0;k<8;++k)sum+=taps[phase][k]*temp[k*stride];
    return static_cast<unsigned char>(clip(round2(sum,11),255));
}
}
#undef FRAC_FN
#undef FRAC_TABLE
#endif

// One lane per selected SB/mode/plane, vector units eighth-luma.
// subpel_math.h is concatenated before this file by the NVRTC builder.
extern "C" __global__ void predict_fractional(const unsigned char* ref,const int* mv8,
 unsigned char* prediction,int w,int h,int visible,int first){
 int lane=blockIdx.x,t=threadIdx.x,sb=first+lane/6,p=lane%3,mode=(lane/3)%2;
 int scale=p?2:1,n=64/scale,pw=w/scale,ph=visible/scale;
 int x=sb%(w/64)*n,y=sb/(w/64)*n;
 int off=p?w*h+(p-1)*w*h/4:0;
 int dy=mode?mv8[sb*2]*2/scale:0,dx=mode?mv8[sb*2+1]*2/scale:0;
 int ix=frac::floor_div(dx,16),iy=frac::floor_div(dy,16);
 int fx=dx-16*ix,fy=dy-16*iy;
 __shared__ int tmp[71*64];
 for(int i=t;i<(n+7)*n;i+=128){
    const unsigned char* row=ref+off+frac::clip(y+iy+i/n-3,ph-1)*pw;
    tmp[i]=frac::horizontal(row,pw,x+ix+i%n,fx);
 }
 __syncthreads();
 for(int i=t;i<n*n;i+=128)prediction[lane*4096+i]=frac::vertical(tmp+i,n,fy);
}

// A03 exact same interpolation, narrower intermediate and identity phases.
// Horizontal absolute tap sum <= 256; |round2(sum,3)| <=8160.
#ifdef __CUDACC__
#define FS __device__ __forceinline__
#else
#define FS inline
#endif
namespace frac_small {
FS short horizontal(const unsigned char* row,int w,int x,int phase){
    return static_cast<short>(phase?frac::horizontal(row,w,x,phase):16*row[frac::clip(x,w-1)]);
}
FS unsigned char vertical(const short* temp,int stride,int phase){
    if(!phase)return static_cast<unsigned char>(frac::clip(frac::round2(temp[3*stride],4),255));
    int sum=0;for(int k=0;k<8;++k)sum+=frac::taps[phase][k]*temp[k*stride];
    return static_cast<unsigned char>(frac::clip(frac::round2(sum,11),255));
}
}
#ifdef __CUDACC__
extern "C" __global__ void predict_fractional_small(const unsigned char* ref,const int* mv8,
 unsigned char* prediction,int w,int h,int visible,int first){
 int lane=blockIdx.x,t=threadIdx.x,sb=first+lane/6,p=lane%3,mode=(lane/3)%2;
 int scale=p?2:1,n=64/scale,pw=w/scale,ph=visible/scale;
 int x=sb%(w/64)*n,y=sb/(w/64)*n,off=p?w*h+(p-1)*w*h/4:0;
 int dy=mode?mv8[sb*2]*2/scale:0,dx=mode?mv8[sb*2+1]*2/scale:0;
 int ix=frac::floor_div(dx,16),iy=frac::floor_div(dy,16),fx=dx-16*ix,fy=dy-16*iy;
 __shared__ short tmp[71*64];
 for(int i=t;i<(n+7)*n;i+=128){
    const unsigned char* row=ref+off+frac::clip(y+iy+i/n-3,ph-1)*pw;
    tmp[i]=frac_small::horizontal(row,pw,x+ix+i%n,fx);
 }
 __syncthreads();
 for(int i=t;i<n*n;i+=128)prediction[lane*4096+i]=frac_small::vertical(tmp+i,n,fy);
}
#endif
#undef FS

// Exact two-basin half-pel refinement of the integer partition result.
// One cooperative block per leaf, sequential candidate decisions, reusable
// plane scratch. Shared subpel_math.h / fractional_small.h arithmetic.
namespace partition_frac {
__device__ bool valid(int dy,int dx,int x,int y,int n,int w,int visible){
    return mag(dy)<=128&&mag(dx)<=128&&x*8+dx>=0&&x*8+dx<=8*(w-n)&&y*8+dy>=0&&y*8+dy<=8*(visible-n);
}
__device__ bool less(int e,int dy,int dx,int b,int by,int bx){
    int m=mag(dy)+mag(dx),bm=mag(by)+mag(bx);
    return e<b||(e==b&&(m<bm||(m==bm&&(dy<by||(dy==by&&dx<bx)))));
}
__device__ int score(const unsigned char* src,const unsigned char* ref,int w,int h,int visible,
    int x,int y,int n,int dy,int dx,short* tmp,int* sums,unsigned char* pred){
    int t=threadIdx.x,e=0;
    for(int p=0;p<3;p++){
        int s=p?2:1,pn=n/s,pw=w/s,ph=visible/s,px=x/s,py=y/s;
        int off=p?w*h+(p-1)*w*h/4:0,xx=dx*2/s,yy=dy*2/s;
        int ix=frac::floor_div(xx,16),iy=frac::floor_div(yy,16),fx=xx-16*ix,fy=yy-16*iy;
        for(int i=t;i<(pn+7)*pn;i+=128){
            const unsigned char* row=ref+off+frac::clip(py+iy+i/pn-3,ph-1)*pw;
            tmp[i]=frac_small::horizontal(row,pw,px+ix+i%pn,fx);
        }
        __syncthreads();
        for(int i=t;i<pn*pn;i+=128){
            unsigned char a=frac_small::vertical(tmp+i,pn,fy);
            int d=int(src[off+(py+i/pn)*pw+px+i%pn])-int(a);
            e+=d*d;
            if(pred)pred[(p==0?0:p==1?n*n:n*n*5/4)+i]=a;
        }
        __syncthreads();
    }
    sums[t]=e;__syncthreads();
    for(int s=64;s;s>>=1){if(t<s)sums[t]+=sums[t+s];__syncthreads();}
    int result=sums[0];__syncthreads();return result;
}
}
extern "C" __global__ void partition_refine16(const unsigned char* src,const unsigned char* ref,
    const int* seeds,int* results,unsigned char* prediction,int w,int h,int visible,int first){
    int leaf=first+blockIdx.x,sb=leaf/5,part=leaf%5,n=part?32:64;
    int x=64*(sb%(w/64))+(part?32*((part-1)%2):0),y=64*(sb/(w/64))+(part?32*((part-1)/2):0);
    int* o=results+6*leaf;int t=threadIdx.x;
    if((y/64+1)*64>visible){if(t==0){for(int i=0;i<6;i++)o[i]=0;o[4]=-1;o[5]=-1;}return;}
    __shared__ short tmp[71*64];__shared__ int sums[128];
    int sy=seeds[leaf*3],sx=seeds[leaf*3+1];
    if(!partition_frac::valid(sy,sx,x,y,n,w,visible))sy=sx=0;
    int by=sy,bx=sx;
    int se=partition_frac::score(src,ref,w,h,visible,x,y,n,sy,sx,tmp,sums,nullptr),be=se;
    for(int basin=0;basin<2;basin++){
        int cy=basin?0:sy,cx=basin?0:sx;
        for(int step=8;step>=4;step/=2){
            int ly=cy,lx=cx,le=2147483647;
            for(int j=-step;j<=step;j+=step)for(int i=-step;i<=step;i+=step){
                int dy=cy+j,dx=cx+i;
                if((!dy&&!dx)||!partition_frac::valid(dy,dx,x,y,n,w,visible))continue;
                int e=partition_frac::score(src,ref,w,h,visible,x,y,n,dy,dx,tmp,sums,nullptr);
                if(partition_frac::less(e,dy,dx,le,ly,lx)){le=e;ly=dy;lx=dx;}
            }
            if(le!=2147483647){cy=ly;cx=lx;}
            // If no valid neighbor, current remains unchanged. Its score
            // cannot improve the best already visited in the prior step.
            if((cy||cx)&&le!=2147483647&&partition_frac::less(le,cy,cx,be,by,bx)){be=le;by=cy;bx=cx;}
        }
    }
    if(t==0){o[0]=sy;o[1]=sx;o[2]=by;o[3]=bx;o[4]=se;o[5]=be;}
    if(by%16||bx%16)partition_frac::score(src,ref,w,h,visible,x,y,n,by,bx,tmp,sums,prediction+leaf*6144);
}

// Concatenated after accepted E01 inverse.cu and H01 search.cu.
// Each lane is one SB/mode/plane; candidates anchor, short, full.
// Fixed record: status, SSE, 16 signed coefficients, 4096 byte pixels.
constexpr int RS=4172; // trailing int: exact zero-residual SSE (anchor record)
__device__ int* record(unsigned char* out,int lane,int c){
 return reinterpret_cast<int*>(out+(lane*3+c)*RS);
}
__device__ long long rr(long long a,long long b){return a>=0?(a+b/2)/b:-((-a+b/2)/b);}
__device__ long long sum128(long long v,long long* scratch){
 int t=threadIdx.x;scratch[t]=v;__syncthreads();
 for(int k=64;k;k>>=1){if(t<k)scratch[t]+=scratch[t+k];__syncthreads();}
 long long z=scratch[0];__syncthreads();return z;
}
__device__ void coords(int lane,int first,int w,int h,const long long* motion,
 int &n,int &stride,int &origin,int &delta,int &plane){
 int sb=first+lane/6,mode=(lane/3)%2;plane=lane%3;
 n=plane?32:64;stride=plane?w/2:w;int s=plane?2:1;
 int off=plane?w*h+(plane-1)*w*h/4:0;
 origin=off+(sb/(w/64)*n)*stride+sb%(w/64)*n;
 delta=mode?(int(motion[sb*6+3])/s)*stride+int(motion[sb*6+2])/s:0;
}
extern "C" __global__ void propose(const unsigned char* src,const unsigned char* ref,
 const long long* motion,const int* tables,const int* basis,const long long* norms,
 unsigned char* out,int w,int h,int first,const unsigned char* prediction){
 int lane=blockIdx.x,t=threadIdx.x,n,stride,origin,delta,p;
 coords(lane,first,w,h,motion,n,stride,origin,delta,p);
 int count=n*n;const int* table=tables+(p?4095:0);int length=table[0];const int* levels=table+1;
 const int* b=basis+(p?15*4096:0);const long long* norm=norms+(p?15:0);
 int* a=record(out,lane,0),*sh=record(out,lane,1),*fu=record(out,lane,2);
 unsigned char* pixels=reinterpret_cast<unsigned char*>(a+18);
 __shared__ long long tmp[128];
 __shared__ int residual[4096],bestq,bestr,besterr,j,qs[16];
 long long diff=0;
 for(int i=t;i<count;i+=128){int o=origin+i/n*stride+i%n;diff+=int(src[o])-int(prediction?prediction[lane*4096+i]:ref[o+delta]);}
 long long total=sum128(diff,tmp);
 if(t==0){
  int lo=0,hi=length;
  while(lo<hi){int mid=(lo+hi)/2;if(static_cast<long long>(levels[2*mid])*count<total)lo=mid+1;else hi=mid;}
  j=lo;besterr=2147483647;bestq=0;bestr=0;
 }
 __syncthreads();
 for(int k=0;k<6;++k){
  int idx=max(0,j-2)+k;
  bool use=k==5||idx<min(length,j+3);
  int r=k==5||!use?0:levels[2*idx],q=k==5||!use?0:levels[2*idx+1];
  long long e=0;
  for(int i=t;i<count;i+=128){int o=origin+i/n*stride+i%n;int d=int(src[o])-pixel(prediction?prediction[lane*4096+i]:ref[o+delta],r);e+=d*d;}
  int v=int(sum128(e,tmp));
  if(t==0&&k==5)a[1042]=v; // reuse existing explicit zero DC candidate
  if(t==0&&use&&(v<besterr||(v==besterr&&(mag(q)<mag(bestq)||(mag(q)==mag(bestq)&&(q<bestq||(q==bestq&&r<bestr))))))){
    besterr=v;bestq=q;bestr=r;
  }
  __syncthreads();
 }
 for(int i=t;i<count;i+=128){int o=origin+i/n*stride+i%n;int v=pixel(prediction?prediction[lane*4096+i]:ref[o+delta],bestr);pixels[i]=v;residual[i]=int(src[o])-v;}
 if(t==0){a[0]=0;a[1]=besterr;a[2]=bestq;qs[0]=bestq;for(int k=1;k<16;++k)a[2+k]=0;}
 __syncthreads();
 for(int k=0;k<15;++k){
  long long dot=0;for(int i=t;i<count;i+=128)dot+=static_cast<long long>(residual[i])*b[k*count+i];
  long long val=sum128(dot,tmp);
  if(t==0){long long q=rr(32*val,norm[k]);qs[k+1]=int(q<-63?-63:q>63?63:q);}
  __syncthreads();
  int q=qs[k+1];if(q)for(int i=t;i<count;i+=128)residual[i]-=int(rr(static_cast<long long>(q)*b[k*count+i],32));
  __syncthreads();
 }
 if(t==0){
  bool short_ac=false,full_ac=false,different=false;
  for(int k=0;k<16;++k){int s=k<5?qs[k]:0;sh[k+2]=s;fu[k+2]=qs[k];
   if(k){short_ac|=s!=0;full_ac|=qs[k]!=0;different|=s!=qs[k];}}
  sh[0]=short_ac?0:-1;fu[0]=full_ac&&different?0:-1;sh[1]=fu[1]=-1;
 }
}
__device__ __constant__ int sparse_scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
extern "C" __global__ void reconstruct(const unsigned char* src,const unsigned char* ref,
 const long long* motion,unsigned char* out,int w,int h,int first,int qi,const unsigned char* prediction){
 int lane=blockIdx.x/2,c=blockIdx.x%2+1,t=threadIdx.x;
 int* a=record(out,lane,c);if(a[0]==-1)return;
 int n,stride,origin,delta,p;coords(lane,first,w,h,motion,n,stride,origin,delta,p);
 __shared__ int matrix[4096],err[64],failure;
 int v[64];
 if(t==0)failure=0;
 if(t<n){
  for(int j=0;j<n;++j)v[j]=0;
  if(t<32)for(int k=0;k<16;++k){int pos=sparse_scan[k];if(pos/32==t)v[pos%32]=dq(a[2+k],qi,n,pos);}
  int e=transform(v,lg(n));err[t]=e?1+t*4096+e:0;
  for(int j=0;j<n;++j)matrix[t*n+j]=clamp16(round2(v[j],rowshift(n)));
 }
 __syncthreads();if(t==0){for(int i=0;i<n;++i)if(err[i]){failure=err[i];break;}a[0]=failure;}
 __syncthreads();if(failure)return;
 int s=0;
 if(t<n){
  for(int i=0;i<n;++i)v[i]=matrix[i*n+t];
  int e=transform(v,lg(n));err[t]=e?1+64*4096+t*4096+e:0;
  unsigned char* pixels=reinterpret_cast<unsigned char*>(a+18);
  for(int i=0;i<n;++i){int o=origin+i*stride+t,r=round2(v[i],4);int z=pixel(prediction?prediction[lane*4096+i*n+t]:ref[o+delta],r);
   pixels[i*n+t]=z;int d=int(src[o])-z;s+=d*d;}
 }
 __syncthreads();if(t==0){for(int i=0;i<n;++i)if(err[i]){failure=err[i];break;}a[0]=failure;}
 __syncthreads();err[t]=s;__syncthreads();
 for(int k=32;k;k>>=1){if(t<k)err[t]+=err[t+k];__syncthreads();}
 if(t==0)a[1]=failure?-1:err[0];
}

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

// Bounded 8-bit 4:2:0 loop filter. AV1 7.14, same profile as g06i/deblock.py.

#ifndef __CUDACC__
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#define FILTER_FN inline
#define FILTER_CONST static constexpr
#else
#define FILTER_FN __device__ __forceinline__
#define FILTER_CONST __device__ __constant__
#endif
namespace deblock_native {
FILTER_FN int minimum(int a,int b){return a<b?a:b;}
FILTER_FN int maximum(int a,int b){return a>b?a:b;}
FILTER_FN int clamp(int a,int lo,int hi){return minimum(maximum(a,lo),hi);}
FILTER_FN int absolute(int a){return a<0?-a:a;}
FILTER_FN int clamp_s(int v) {return clamp(v,-128,127);}
// Floor division, including negative values; do not rely on signed right shift.
FILTER_FN int shift(int v,int n) {return v>=0?v>>n:-((-v+(1<<n)-1)>>n);}
struct Thresholds {int limit,blimit,hev;};
FILTER_FN Thresholds thresholds(int level,int sharp) {
    int limit=maximum(1,level>>(sharp>4?2:sharp?1:0));
    if(sharp)limit=minimum(9-sharp,limit);
    return {limit,2*(level+2)+limit,level>>4};
}
FILTER_FN void sample(unsigned char* q,int step,bool chroma,Thresholds t) {
    int p[4],r[4];const int n=chroma?3:4;
    for(int j=0;j<n;++j){p[j]=q[-(j+1)*step];r[j]=q[j*step];}
    if(2*absolute(p[0]-r[0])+absolute(p[1]-r[1])/2>t.blimit)return;
    bool flat=true;
    for(int j=1;j<n;++j){
        if(absolute(p[j]-p[j-1])>t.limit||absolute(r[j]-r[j-1])>t.limit)return;
        flat=flat&&absolute(p[j]-p[0])<=1&&absolute(r[j]-r[0])<=1;
    }
    if(flat){
        int k=chroma?2:3,k2=chroma?1:0,s=3;
        if(!chroma){
            bool wide=true;
            for(int j=5;j<=7;++j)wide=wide&&absolute(q[-j*step]-p[0])<=1&&absolute(q[(j-1)*step]-r[0])<=1;
            if(wide){k=6;k2=1;s=4;}
        }
        int vals[12];
        for(int i=-k;i<k;++i){
            int sum=1<<(s-1);
            for(int j=-k;j<=k;++j)sum+=q[clamp(i+j,-k-1,k)*step]*(absolute(j)<=k2?2:1);
            vals[i+k]=sum>>s;
        }
        for(int i=-k;i<k;++i)q[i*step]=static_cast<unsigned char>(vals[i+k]);
    }else{
        bool hev=absolute(p[1]-p[0])>t.hev||absolute(r[1]-r[0])>t.hev;
        int f=clamp_s((hev?clamp_s(p[1]-r[1]):0)+3*(r[0]-p[0]));
        int f1=shift(clamp_s(f+4),3),f2=shift(clamp_s(f+3),3);
        q[0]=static_cast<unsigned char>(clamp_s(r[0]-128-f1)+128);
        q[-step]=static_cast<unsigned char>(clamp_s(p[0]-128+f2)+128);
        if(!hev){
            f=shift(f1+1,1);
            q[step]=static_cast<unsigned char>(clamp_s(r[1]-128-f)+128);
            q[-2*step]=static_cast<unsigned char>(clamp_s(p[1]-128+f)+128);
        }
    }
}
}

#undef FILTER_FN
#undef FILTER_CONST

// AV1 8-bit CDEF: scalar reference-independent implementation.

#ifndef __CUDACC__
#include <algorithm>
#include <cstdint>
#include <cstdlib>
#define FILTER_FN inline
#define FILTER_CONST static constexpr
#else
#define FILTER_FN __device__ __forceinline__
#define FILTER_CONST __device__ __constant__
#endif
namespace cdef_native {
FILTER_FN int minimum(int a,int b){return a<b?a:b;}
FILTER_FN int maximum(int a,int b){return a>b?a:b;}
FILTER_FN int clamp(int a,int lo,int hi){return minimum(maximum(a,lo),hi);}
FILTER_FN int absolute(int a){return a<0?-a:a;}
FILTER_CONST int dirs[8][2][2]={
    {{1,-1},{2,-2}},{{1,0},{2,-1}},{{1,0},{2,0}},{{1,0},{2,1}},
    {{1,1},{2,2}},{{0,1},{1,2}},{{0,1},{0,2}},{{0,1},{-1,2}}};
FILTER_FN int msb(int x){int n=0;while(x>1){x>>=1;++n;}return n;}
FILTER_FN int direction(const unsigned char* a,int stride,int& var){
    int sum[8][15]={},count[8][15]={};
    for(int y=0;y<8;++y)for(int x=0;x<8;++x){
        const int v=int(a[y*stride+x])-128;
        const int k[8]={y+x,y+x/2,y,3+y-x/2,7+y-x,3-y/2+x,x,y/2+x};
        for(int d=0;d<8;++d){sum[d][k[d]]+=v;++count[d][k[d]];}
    }
    long long cost[8]={};int best=0;
    for(int d=0;d<8;++d){
        for(int k=0;k<15;++k)if(count[d][k])cost[d]+=static_cast<long long>(sum[d][k])*sum[d][k]*(840/count[d][k]);
        if(cost[d]>cost[best])best=d;
    }
    var=int((cost[best]-cost[(best+4)%8])>>10);return best;
}
FILTER_FN int adjust(int p,int var){return var?(p*(4+minimum(12,msb(var>>6)))+8)>>4:0;}
FILTER_FN int constrain(int diff,int strength,int damping){
    if(!strength)return 0;
    const int mag=absolute(diff);
    const int v=minimum(mag,maximum(0,strength-(mag>>maximum(0,damping-msb(strength)))));
    return diff<0?-v:v;
}
FILTER_FN unsigned char pixel(const unsigned char* src,int w,int h,int x,int y,int dir,int pri,int sec,int damping){
    const int c=src[y*w+x];int sum=0,lo=c,hi=c;
    for(int k=0;k<3;++k){
        const int strength=k?sec:pri;if(!strength)continue;
        const int d=(dir+(k==1?2:k==2?6:0))%8;
        for(int t=0;t<2;++t){
            const int weight=k?2-t:(pri&1)?3:4-2*t;
            for(int s=-1;s<=1;s+=2){
                const int xx=x+s*dirs[d][t][0],yy=y+s*dirs[d][t][1];
                if(xx<0||yy<0||xx>=w||yy>=h)continue;
                const int v=src[yy*w+xx];lo=minimum(lo,v);hi=maximum(hi,v);
                sum+=weight*constrain(v-c,strength,damping);
            }
        }
    }
    const int shifted=8+sum-(sum<0);
    const int rounded=shifted>=0?shifted/16:-((-shifted+15)/16);
    const int val=c+rounded;
    return static_cast<unsigned char>(pri&&sec?clamp(val,lo,hi):val);
}
}

#undef FILTER_FN
#undef FILTER_CONST

// Exact restricted AV1 loop filters. Existing native deblock and CDEF
// helpers are concatenated before this source by cuda_source.
#ifdef __CUDACC__
#define LF __device__ __forceinline__
#else
#define LF inline
#endif
namespace loop_filter {
LF int mn(int a,int b){return a<b?a:b;}
LF int mx(int a,int b){return a>b?a:b;}
LF int clip(int a,int lo,int hi){return mn(mx(a,lo),hi);}
LF bool edge(int p,int x,int y,int w,const unsigned char* flags,const unsigned char* grid,int has_grid,int vertical){
    int n=(!p&&has_grid)?16:32/(p?2:1);
    if(!p&&has_grid)return (vertical?x:y)%grid[(y/16)*(w/16)+x/16]==0;
    if((vertical?x:y)/n%2==0)return true;
    int kind=flags[(y/(2*n))*(w/64)+x/(2*n)];
    return kind==1||(!p&&kind==2);
}
// Each edge sample has at most 7 pixels of read radius, < half the
// minimum admitted edge spacing of 16. Different rows/columns disjoint.
LF void deblock_at(unsigned char* frame,const unsigned char* flags,const unsigned char* grid,
    int has_grid,int w,int h,int p,int index,int vertical,int level,int chroma,int sharp){
    int s=p?2:1,pw=w/s,ph=h/s,n=(!p&&has_grid)?16:32/s;
    int lvl=p?chroma:level;
    int edges=vertical?pw/n-1:ph/n-1;
    if(!lvl||index>=edges*(vertical?ph:pw))return;
    int x=vertical?(index%edges+1)*n:index%pw;
    int y=vertical?index/edges:(index/pw+1)*n;
    if(!edge(p,x/n*n,y/n*n,w,flags,grid,has_grid,vertical))return;
    int off=p?w*h+(p-1)*w*h/4:0;
    deblock_native::sample(frame+off+y*pw+x,vertical?1:pw,p!=0,deblock_native::thresholds(lvl,sharp));
}
// Eight independent direction sums, same ordering and first maximum.
LF int direction_key(int d,int x,int y){
    switch(d){case 0:return y+x;case 1:return y+x/2;case 2:return y;case 3:return 3+y-x/2;
    case 4:return 7+y-x;case 5:return 3-y/2+x;case 6:return x;default:return y/2+x;}
}
LF long long direction_cost(const unsigned char* src,int w,int d){
    int sum[15]={},count[15]={};
    for(int y=0;y<8;++y)for(int x=0;x<8;++x){
        int k=direction_key(d,x,y);sum[k]+=int(src[y*w+x])-128;++count[k];
    }
    long long cost=0;
    for(int k=0;k<15;++k)if(count[k])cost+=static_cast<long long>(sum[k])*sum[k]*(840/count[k]);
    return cost;
}
LF int direction_best(const long long* cost,int& var){
    int best=0;for(int d=1;d<8;++d)if(cost[d]>cost[best])best=d;
    var=int((cost[best]-cost[(best+4)%8])>>10);return best;
}
LF void cdef_at(const unsigned char* src,unsigned char* dst,int w,int h,int x,int y,int t,
    bool skip,int dir,int var,int damping,int yp,int ys,int cp,int cs){
    if(t>=96)return;
    int p=t<64?0:t<80?1:2,k=t-(p==0?0:p==1?64:80),s=p?2:1,n=8/s,pw=w/s,ph=h/s;
    int xx=x/s+k%n,yy=y/s+k/n,off=p?w*h+(p-1)*w*h/4:0;
    int pri=p?cp:cdef_native::adjust(yp,var),sec=p?cs:ys;
    int i=off+yy*pw+xx;
    dst[i]=skip||(!pri&&!sec)?src[i]:cdef_native::pixel(src+off,pw,ph,xx,yy,(p?cp:yp)?dir:0,pri,sec,damping-(p!=0));
}
LF int stripe_start(int y,int scale){int first=56/scale,step=64/scale;return y<first?0:first+(y-first)/step*step;}
LF int stripe_end(int start,int h,int scale){return mn(h,start?start+64/scale:56/scale);}
LF int context_pixel(const unsigned char* src,const unsigned char* pre,int w,int h,int start,int end,int x,int y){
    const unsigned char* a=src;int row=clip(y,0,h-1);
    if(y<start&&start){a=pre;row=mx(start-2,y);}
    if(y>=end&&end<h){a=pre;row=mn(end+1,y);}
    return a[row*w+clip(x,0,w-1)];
}
LF int tap_at(const int* k,int j){return j==3?128-2*(k[0]+k[1]+k[2]):k[j<3?j:6-j];}
LF short wiener_mid(const unsigned char* src,const unsigned char* pre,int w,int h,int start,int end,int x,int y,const int* k){
    int sum=16388;for(int j=0;j<7;++j)sum+=tap_at(k,j)*context_pixel(src,pre,w,h,start,end,x+j-3,y);
    return static_cast<short>(clip(sum/8,0,8191));
}
LF unsigned char wiener_out(const short* tmp,int stride,const int* k){
    int sum=1024-262144;for(int j=0;j<7;++j)sum+=tap_at(k,j)*tmp[j*stride];
    return static_cast<unsigned char>(clip(sum/2048,0,255));
}
LF unsigned char horizontal_only(const unsigned char* src,int w,int i,int tap){
    int x=i%w,y=i/w,v=tap*(src[y*w+mx(0,x-1)]+src[y*w+mn(w-1,x+1)])+(128-2*tap)*src[i];
    int mid=clip((v+16388)/8,0,8191);return static_cast<unsigned char>(clip((mid-2040)/16,0,255));
}
// Tile stats are reused across the 8x8 output pixels. 10x10 halo
// entries per branch; radius-two only uses odd stripe-relative rows.
struct AB {int a,b;};
LF AB sgr_stat(const unsigned char* src,const unsigned char* pre,int w,int h,int start,int end,int x,int y,int r,int scale){
    int sum=0,sq=0,n=(2*r+1)*(2*r+1),recip=(4096+n/2)/n;
    for(int dy=-r;dy<=r;++dy)for(int dx=-r;dx<=r;++dx){
        int v=context_pixel(src,pre,w,h,start,end,x+dx,y+dy);sum+=v;sq+=v*v;
    }
    int z=mn(255,int((static_cast<long long>(n*sq-sum*sum)*scale+(1<<19))>>20));
    int a=z==0?1:z==255?256:(256*z+(z+1)/2)/(z+1);
    return {a,((256-a)*sum*recip+2048)>>12};
}
LF int sgr_delta(const AB* a,int pitch,int u,int relative_y,int r){
    int av=0,bv=0,shift=9;
    if(r==1){for(int dy=-1;dy<=1;++dy)for(int dx=-1;dx<=1;++dx){
        int weight=dy&&dx?3:4;auto q=a[dy*pitch+dx];av+=weight*q.a;bv+=weight*q.b;
    }}else if(relative_y&1){
        shift=8;for(int dx=-1;dx<=1;++dx){int weight=dx?5:6;auto q=a[dx];av+=weight*q.a;bv+=weight*q.b;}
    }else{for(int dy=-1;dy<=1;dy+=2)for(int dx=-1;dx<=1;++dx){
        int weight=dx?5:6;auto q=a[dy*pitch+dx];av+=weight*q.a;bv+=weight*q.b;
    }}
    return ((av*u+bv+(1<<(shift-1)))>>shift)-(u<<4);
}
LF unsigned char sgr_out(const unsigned char* src,int i,int relative_y,const AB* a,const AB* b,int s2,int s1,int q0,int q1){
    int u=src[i],total=u<<11;
    if(s2)total+=q0*sgr_delta(a,10,u,relative_y,2);
    if(s1)total+=q1*sgr_delta(b,10,u,relative_y,1);
    return static_cast<unsigned char>(clip((total+1024)/2048,0,255));
}
}
#ifdef __CUDACC__
extern "C" __global__ void filter_deblock(unsigned char* frame,const unsigned char* map,int has_grid,int w,int h,int p,int vertical,int level,int chroma,int sharp,int first){
    int index=first+blockIdx.x*128+threadIdx.x;
    loop_filter::deblock_at(frame,map,map+(w/64)*(h/64),has_grid,w,h,p,index,vertical,level,chroma,sharp);
}
extern "C" __global__ void filter_cdef(const unsigned char* src,unsigned char* dst,const unsigned char* skip,int w,int h,int damping,int yp,int ys,int cp,int cs,int first){
    using namespace loop_filter;
    int b=first+blockIdx.x,x=b%(w/8)*8,y=b/(w/8)*8,t=threadIdx.x;
    bool ignored=skip[(y/32)*(w/32)+x/32]!=0;
    __shared__ long long costs[8];__shared__ int dir,var;
    if(t<8)costs[t]=ignored?0:direction_cost(src+y*w+x,w,t);
    __syncthreads();
    if(t==0)dir=direction_best(costs,var);
    __syncthreads();
    cdef_at(src,dst,w,h,x,y,t,ignored,dir,var,damping,yp,ys,cp,cs);
}
extern "C" __global__ void filter_wiener_h(const unsigned char* src,unsigned char* dst,int w,int h,int tap,int first){
    int i=first+blockIdx.x*128+threadIdx.x;
    if(i<w*h*3/2)dst[i]=i<w*h?loop_filter::horizontal_only(src,w,i,tap):src[i];
}
// 16x8 tiles, 14 rows of horizontal results reused by 8 output rows.
// Stripe boundaries are divisible by 4 (chroma first stripe 28),
// so map tiles separately per stripe, never cross one.
extern "C" __global__ void filter_wiener_tile(const unsigned char* src,const unsigned char* pre,unsigned char* dst,
    const int* taps,int width,int height,int p,int start,int end,int first){
    using namespace loop_filter;
    int scale=p?2:1,w=width/scale,h=height/scale,off=p?width*height+(p-1)*width*height/4:0;
    src+=off;pre+=off;dst+=off;taps+=6*p;
    int t=threadIdx.x,b=first+blockIdx.x,x=b%(w/16)*16,y=start+b/(w/16)*8;
    __shared__ short tmp[14*16];
    for(int k=t;k<14*16;k+=128)tmp[k]=wiener_mid(src,pre,w,h,start,end,x+k%16,y+k/16-3,taps+3);
    __syncthreads();
    if(y+t/16<end)dst[(y+t/16)*w+x+t%16]=wiener_out(tmp+t,16,taps);
}
extern "C" __global__ void filter_copy_chroma(const unsigned char* src,unsigned char* dst,int w,int h,int first){
    int i=w*h+first+blockIdx.x*128+threadIdx.x;if(i<w*h*3/2)dst[i]=src[i];
}
extern "C" __global__ void filter_sgr_tile(const unsigned char* src,const unsigned char* pre,unsigned char* dst,int w,int h,
    int start,int end,int s2,int s1,int q0,int q1,int first){
    using namespace loop_filter;
    int t=threadIdx.x,b=first+blockIdx.x,x=b%(w/8)*8,y=start+b/(w/8)*8;
    __shared__ AB a[100],bb[100];
    if(t<100){
        int xx=x+t%10-1,yy=y+t/10-1;
        if(s2&&(yy-start)%2!=0)a[t]=sgr_stat(src,pre,w,h,start,end,xx,yy,2,s2);
        if(s1)bb[t]=sgr_stat(src,pre,w,h,start,end,xx,yy,1,s1);
    }
    __syncthreads();
    if(t<64&&y+t/8<end){
        int k=(t/8+1)*10+t%8+1,i=(y+t/8)*w+x+t%8;
        dst[i]=sgr_out(src,i,y+t/8-start,a+k,bb+k,s2,s1,q0,q1);
    }
}
#endif
#undef LF

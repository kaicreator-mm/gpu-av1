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

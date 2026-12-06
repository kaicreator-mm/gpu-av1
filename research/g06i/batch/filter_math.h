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

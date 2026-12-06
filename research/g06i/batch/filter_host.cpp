// Execute the actual shared tile/pixel helpers with the same launch indexing.
#include "../../g06g/native/deblock.h"
#include "../../g06g/native/cdef.h"
#include "filter_math.h"
using namespace loop_filter;
extern "C" void host_deblock(unsigned char* frame,const unsigned char* map,int has_grid,int w,int h,int p,int vertical,int level,int chroma,int sharp,int first,int blocks){
 for(int i=first;i<first+blocks*128;++i)deblock_at(frame,map,map+(w/64)*(h/64),has_grid,w,h,p,i,vertical,level,chroma,sharp);
}
extern "C" void host_cdef(const unsigned char* src,unsigned char* dst,const unsigned char* skip,int w,int h,int damping,int yp,int ys,int cp,int cs,int first,int blocks){
 for(int b=first;b<first+blocks;++b){
    int x=b%(w/8)*8,y=b/(w/8)*8;bool ignored=skip[(y/32)*(w/32)+x/32]!=0;
    long long costs[8];for(int d=0;d<8;++d)costs[d]=ignored?0:direction_cost(src+y*w+x,w,d);
    int var=0,dir=direction_best(costs,var);
    for(int t=0;t<96;++t)cdef_at(src,dst,w,h,x,y,t,ignored,dir,var,damping,yp,ys,cp,cs);
 }
}
extern "C" void host_wiener_h(const unsigned char* src,unsigned char* dst,int w,int h,int tap,int first,int blocks){
 for(int i=first;i<first+blocks*128&&i<w*h*3/2;++i)dst[i]=i<w*h?horizontal_only(src,w,i,tap):src[i];
}
extern "C" void host_wiener_tile(const unsigned char* src,const unsigned char* pre,unsigned char* dst,const int* taps,
 int width,int height,int p,int start,int end,int first,int blocks){
 int scale=p?2:1,w=width/scale,h=height/scale,off=p?width*height+(p-1)*width*height/4:0;
 src+=off;pre+=off;dst+=off;taps+=6*p;
 for(int b=first;b<first+blocks;++b){
    int x=b%(w/16)*16,y=start+b/(w/16)*8;short tmp[14*16];
    for(int k=0;k<14*16;++k)tmp[k]=wiener_mid(src,pre,w,h,start,end,x+k%16,y+k/16-3,taps+3);
    for(int t=0;t<128;++t)if(y+t/16<end)dst[(y+t/16)*w+x+t%16]=wiener_out(tmp+t,16,taps);
 }
}
extern "C" void host_copy_chroma(const unsigned char* src,unsigned char* dst,int w,int h,int first,int blocks){
 for(int i=w*h+first;i<w*h+first+blocks*128&&i<w*h*3/2;++i)dst[i]=src[i];
}
extern "C" void host_sgr_tile(const unsigned char* src,const unsigned char* pre,unsigned char* dst,int w,int h,
 int start,int end,int s2,int s1,int q0,int q1,int first,int blocks){
 for(int b=first;b<first+blocks;++b){
    int x=b%(w/8)*8,y=start+b/(w/8)*8;AB a[100],bb[100];
    for(int t=0;t<100;++t){
        int xx=x+t%10-1,yy=y+t/10-1;
        if(s2&&(yy-start)%2!=0)a[t]=sgr_stat(src,pre,w,h,start,end,xx,yy,2,s2);
        if(s1)bb[t]=sgr_stat(src,pre,w,h,start,end,xx,yy,1,s1);
    }
    for(int t=0;t<64;++t)if(y+t/8<end){
        int k=(t/8+1)*10+t%8+1,i=(y+t/8)*w+x+t%8;
        dst[i]=sgr_out(src,i,y+t/8-start,a+k,bb+k,s2,s1,q0,q1);
    }
 }
}

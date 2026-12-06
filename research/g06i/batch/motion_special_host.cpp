#include "../../g06h/h01/motion_warp.h"
#include "../../g06g/native/subpel_math.h"
#include "fractional_small.h"
extern "C" int motion_special_host(const unsigned char* src,const unsigned char* ref,int w,int h,int radius,long long* out){
    using namespace motion_warp;
    if(!src||!ref||!out||w%64||h%64||(radius!=16&&radius!=32))return 1;
    for(int y=0;y<h;y+=64)for(int x=0;x<w;x+=64){
        int step=radius/8,count=0,zero=-1;auto best=invalid;
        for(int k=0;k<289;++k){
            int dx=step*(k%17)-radius,dy=step*(k/17)-radius;
            if(!legal(x,y,dx,dy,w,h))continue;
            int e=0;for(int t=0;t<128;++t)e+=partial<128>(src,ref,w,h,x,y,dx,dy,t);
            ++count;if(k==144){zero=e;continue;}auto v=key(e,dx,dy);if(v<best)best=v;
        }
        if(radius==32){
            int cx=int(best&127)-32,cy=int((best>>7)&127)-32;
            for(int k=0;k<8;++k){
                int pos=k+(k>=4),dx=cx+2*(pos%3)-2,dy=cy+2*(pos/3)-2;
                if((!dx&&!dy)||ab(dx)>32||ab(dy)>32||!legal(x,y,dx,dy,w,h))continue;
                int e=0;for(int t=0;t<32;++t)e+=partial<32>(src,ref,w,h,x,y,dx,dy,t);
                auto v=key(e,dx,dy);if(v<best)best=v;
            }
        }
        write(out+6*(y/64*(w/64)+x/64),zero,best,count);
    }
    return 0;
}
extern "C" int prediction_special_host(const unsigned char* ref,int w,int h,int n,int x,int y,int dx,int dy,unsigned char* out,int small){
    if(!ref||!out||w<=0||h<=0||(n!=32&&n!=64))return 1;
    int ix=frac::floor_div(dx,16),iy=frac::floor_div(dy,16),fx=dx-16*ix,fy=dy-16*iy;
    short tmp[71*64];int original[71*64];
    for(int i=0;i<(n+7)*n;++i){
        auto row=ref+frac::clip(y+iy+i/n-3,h-1)*w;
        if(small)tmp[i]=frac_small::horizontal(row,w,x+ix+i%n,fx);
        else original[i]=frac::horizontal(row,w,x+ix+i%n,fx);
    }
    for(int i=0;i<n*n;++i)out[i]=small?frac_small::vertical(tmp+i,n,fy):frac::vertical(original+i,n,fy);
    return 0;
}

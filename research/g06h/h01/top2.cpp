// H01 exact top2 motion search, CPU comparator. Output row: zero SSE,
// nonzero valid, dx, dy, nonzero SSE, valid candidate count.
#include <cstdint>
#include <tuple>
#include <cstdlib>
#include <limits>
using I=std::int64_t;
extern "C" int search_top2(const unsigned char* src,const unsigned char* ref,int w,int h,int radius,I* out){
    if(!src||!ref||!out||!((w==192&&h==256)||(w==640&&h==384)||(w==1280&&h==768)||(w==1920&&h==1088))||radius<0||radius>16||radius%2)return 1;
    for(int by=0;by<h/64;++by)for(int bx=0;bx<w/64;++bx){
        const int x=bx*64,y=by*64;
        std::tuple<I,int,int,int> best{std::numeric_limits<I>::max(),0,0,0};
        I zero=-1,count=0;bool found=false;
        for(int dy=-radius;dy<=radius;dy+=2)for(int dx=-radius;dx<=radius;dx+=2){
            if(x+dx<0||y+dy<0||x+dx+64>w||y+dy+64>h)continue;
            I e=0;
            for(int p=0;p<3;++p){
                const int s=p?2:1,n=64/s,stride=w/s,off=p?w*h+(p-1)*w*h/4:0;
                for(int j=0;j<n;++j){
                    const auto* a=src+off+(y/s+j)*stride+x/s;
                    const auto* b=ref+off+((y+dy)/s+j)*stride+(x+dx)/s;
                    for(int i=0;i<n;++i){int d=int(a[i])-int(b[i]);e+=d*d;}
                }
            }
            ++count;
            if(dx==0&&dy==0){zero=e;continue;}
            auto k=std::make_tuple(e,std::abs(dx)+std::abs(dy),dy,dx);
            if(k<best){best=k;found=true;}
        }
        if(zero<0)return 2;
        I* o=out+6*(by*(w/64)+bx);
        o[0]=zero;o[1]=found;o[2]=found?std::get<3>(best):0;
        o[3]=found?std::get<2>(best):0;o[4]=found?std::get<0>(best):-1;o[5]=count;
    }
    return 0;
}

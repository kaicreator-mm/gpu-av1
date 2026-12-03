// Research-only integer displacement search. Not an AV1 encoder or MV syntax.
#include <cstdint>
#include <cstdlib>
#include <tuple>
#include <limits>
using I=std::int64_t;
struct MotionResult { int dx,dy; I sse,zero_sse,candidates; };
extern "C" int motion_search(const std::uint8_t* src,const std::uint8_t* ref,
    int w,int h,int bx,int by,int radius,MotionResult* out){
    if(!src||!ref||!out||w<64||h<64||w>1920||h>1088||
       w%64||h%64||bx<0||by<0||bx>=w/64||by>=h/64||
       radius<0||radius>16||radius%2)return 1;
    int x=bx*64,y=by*64;
    using Key=std::tuple<I,int,int,int>;
    Key best{std::numeric_limits<I>::max(),0,0,0};
    I zero=-1,count=0;
    for(int dy=-radius;dy<=radius;dy+=2)for(int dx=-radius;dx<=radius;dx+=2){
        if(x+dx<0||y+dy<0||x+dx+64>w||y+dy+64>h)continue;
        I error=0;
        for(int p=0;p<3;++p){
            const int scale=p?2:1, stride=w/scale,n=64/scale;
            const int offset=p?w*h+(p-1)*w*h/4:0;
            for(int j=0;j<n;++j){
                const auto* a=src+offset+(y/scale+j)*stride+x/scale;
                const auto* b=ref+offset+((y+dy)/scale+j)*stride+(x+dx)/scale;
                for(int i=0;i<n;++i){int d=int(a[i])-int(b[i]);error+=d*d;}
            }
        }
        if(dx==0&&dy==0)zero=error;
        Key k{error,std::abs(dx)+std::abs(dy),dy,dx};
        if(k<best)best=k;
        ++count;
    }
    if(zero<0||count<=0)return 2;
    *out={std::get<3>(best),std::get<2>(best),std::get<0>(best),zero,count};
    return 0;
}

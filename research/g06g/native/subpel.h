// AV1 EIGHTTAP, unscaled 8-bit single-reference prediction.
// Spec 4f2ff415, section 7.11.3.4, Subpel_Filters[0].
// Round0=3, Round1=11, InterPostRound=0.
#pragma once
#include <algorithm>
namespace subpel {
constexpr int taps[16][8]={
 {0,0,0,128,0,0,0,0},{0,2,-6,126,8,-2,0,0},
 {0,2,-10,122,18,-4,0,0},{0,2,-12,116,28,-8,2,0},
 {0,2,-14,110,38,-10,2,0},{0,2,-14,102,48,-12,2,0},
 {0,2,-16,94,58,-12,2,0},{0,2,-14,84,66,-12,2,0},
 {0,2,-14,76,76,-14,2,0},{0,2,-12,66,84,-14,2,0},
 {0,2,-12,58,94,-16,2,0},{0,2,-12,48,102,-14,2,0},
 {0,2,-10,38,110,-14,2,0},{0,2,-8,28,116,-12,2,0},
 {0,0,-4,18,122,-10,2,0},{0,0,-2,8,126,-6,2,0}
};
inline int floor_div(int v,int d){return v>=0?v/d:-((-v+d-1)/d);}
inline int round2(int v,int n){return floor_div(v+(1<<(n-1)),1<<n);}
inline void predict(const unsigned char* ref,int w,int h,int stride,int x,int y,
                    int n,int dx16,int dy16,unsigned char* out){
    const int ix=floor_div(dx16,16),iy=floor_div(dy16,16);
    const int fx=dx16-16*ix,fy=dy16-16*iy;
    int temp[71*64];
    for(int j=0;j<n+7;++j){
        const auto* row=ref+std::clamp(y+iy+j-3,0,h-1)*stride;
        for(int i=0;i<n;++i){
            int sum=0;
            if(!fx)sum=128*row[std::clamp(x+ix+i,0,w-1)];
            else for(int k=0;k<8;++k)sum+=taps[fx][k]*row[std::clamp(x+ix+i+k-3,0,w-1)];
            temp[j*n+i]=round2(sum,3);
        }
    }
    for(int j=0;j<n;++j)for(int i=0;i<n;++i){
        int sum=0;
        for(int k=0;k<8;++k)sum+=taps[fy][k]*temp[(j+k)*n+i];
        out[j*n+i]=static_cast<unsigned char>(std::clamp(round2(sum,11),0,255));
    }
}
}

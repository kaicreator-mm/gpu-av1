// AV1 EIGHTTAP, unscaled 8-bit single-reference prediction.
// Spec 4f2ff415, section 7.11.3.4, Subpel_Filters[0].
// Round0=3, Round1=11, InterPostRound=0.
#pragma once
#include <algorithm>
#include "subpel_math.h"
namespace subpel {
using frac::floor_div;
inline void predict(const unsigned char* ref,int w,int h,int stride,int x,int y,
                    int n,int dx16,int dy16,unsigned char* out){
    const int ix=floor_div(dx16,16),iy=floor_div(dy16,16);
    const int fx=dx16-16*ix,fy=dy16-16*iy;
    int temp[71*64];
    for(int j=0;j<n+7;++j){
        const auto* row=ref+frac::clip(y+iy+j-3,h-1)*stride;
        for(int i=0;i<n;++i)temp[j*n+i]=frac::horizontal(row,w,x+ix+i,fx);
    }
    for(int j=0;j<n;++j)for(int i=0;i<n;++i)
        out[j*n+i]=frac::vertical(temp+j*n+i,n,fy);
}
}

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

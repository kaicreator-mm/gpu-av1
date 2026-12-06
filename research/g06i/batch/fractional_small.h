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

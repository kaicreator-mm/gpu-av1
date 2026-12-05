// One lane per selected SB/mode/plane, vector units eighth-luma.
// subpel_math.h is concatenated before this file by the NVRTC builder.
extern "C" __global__ void predict_fractional(const unsigned char* ref,const int* mv8,
 unsigned char* prediction,int w,int h,int visible,int first){
 int lane=blockIdx.x,t=threadIdx.x,sb=first+lane/6,p=lane%3,mode=(lane/3)%2;
 int scale=p?2:1,n=64/scale,pw=w/scale,ph=visible/scale;
 int x=sb%(w/64)*n,y=sb/(w/64)*n;
 int off=p?w*h+(p-1)*w*h/4:0;
 int dy=mode?mv8[sb*2]*2/scale:0,dx=mode?mv8[sb*2+1]*2/scale:0;
 int ix=frac::floor_div(dx,16),iy=frac::floor_div(dy,16);
 int fx=dx-16*ix,fy=dy-16*iy;
 __shared__ int tmp[71*64];
 for(int i=t;i<(n+7)*n;i+=128){
    const unsigned char* row=ref+off+frac::clip(y+iy+i/n-3,ph-1)*pw;
    tmp[i]=frac::horizontal(row,pw,x+ix+i%n,fx);
 }
 __syncthreads();
 for(int i=t;i<n*n;i+=128)prediction[lane*4096+i]=frac::vertical(tmp+i,n,fy);
}

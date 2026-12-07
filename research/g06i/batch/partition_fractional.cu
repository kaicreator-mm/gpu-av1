// Exact two-basin half-pel refinement of the integer partition result.
// One cooperative block per leaf, sequential candidate decisions, reusable
// plane scratch. Shared subpel_math.h / fractional_small.h arithmetic.
namespace partition_frac {
__device__ bool valid(int dy,int dx,int x,int y,int n,int w,int visible){
    return mag(dy)<=128&&mag(dx)<=128&&x*8+dx>=0&&x*8+dx<=8*(w-n)&&y*8+dy>=0&&y*8+dy<=8*(visible-n);
}
__device__ bool less(int e,int dy,int dx,int b,int by,int bx){
    int m=mag(dy)+mag(dx),bm=mag(by)+mag(bx);
    return e<b||(e==b&&(m<bm||(m==bm&&(dy<by||(dy==by&&dx<bx)))));
}
__device__ int score(const unsigned char* src,const unsigned char* ref,int w,int h,int visible,
    int x,int y,int n,int dy,int dx,short* tmp,int* sums,unsigned char* pred){
    int t=threadIdx.x,e=0;
    for(int p=0;p<3;p++){
        int s=p?2:1,pn=n/s,pw=w/s,ph=visible/s,px=x/s,py=y/s;
        int off=p?w*h+(p-1)*w*h/4:0,xx=dx*2/s,yy=dy*2/s;
        int ix=frac::floor_div(xx,16),iy=frac::floor_div(yy,16),fx=xx-16*ix,fy=yy-16*iy;
        for(int i=t;i<(pn+7)*pn;i+=128){
            const unsigned char* row=ref+off+frac::clip(py+iy+i/pn-3,ph-1)*pw;
            tmp[i]=frac_small::horizontal(row,pw,px+ix+i%pn,fx);
        }
        __syncthreads();
        for(int i=t;i<pn*pn;i+=128){
            unsigned char a=frac_small::vertical(tmp+i,pn,fy);
            int d=int(src[off+(py+i/pn)*pw+px+i%pn])-int(a);
            e+=d*d;
            if(pred)pred[(p==0?0:p==1?n*n:n*n*5/4)+i]=a;
        }
        __syncthreads();
    }
    sums[t]=e;__syncthreads();
    for(int s=64;s;s>>=1){if(t<s)sums[t]+=sums[t+s];__syncthreads();}
    int result=sums[0];__syncthreads();return result;
}
}
extern "C" __global__ void partition_refine16(const unsigned char* src,const unsigned char* ref,
    const int* seeds,int* results,unsigned char* prediction,int w,int h,int visible,int first){
    int leaf=first+blockIdx.x,sb=leaf/5,part=leaf%5,n=part?32:64;
    int x=64*(sb%(w/64))+(part?32*((part-1)%2):0),y=64*(sb/(w/64))+(part?32*((part-1)/2):0);
    int* o=results+6*leaf;int t=threadIdx.x;
    if((y/64+1)*64>visible){if(t==0){for(int i=0;i<6;i++)o[i]=0;o[4]=-1;o[5]=-1;}return;}
    __shared__ short tmp[71*64];__shared__ int sums[128];
    int sy=seeds[leaf*3],sx=seeds[leaf*3+1];
    if(!partition_frac::valid(sy,sx,x,y,n,w,visible))sy=sx=0;
    int by=sy,bx=sx;
    int se=partition_frac::score(src,ref,w,h,visible,x,y,n,sy,sx,tmp,sums,nullptr),be=se;
    for(int basin=0;basin<2;basin++){
        int cy=basin?0:sy,cx=basin?0:sx;
        for(int step=8;step>=4;step/=2){
            int ly=cy,lx=cx,le=2147483647;
            for(int j=-step;j<=step;j+=step)for(int i=-step;i<=step;i+=step){
                int dy=cy+j,dx=cx+i;
                if((!dy&&!dx)||!partition_frac::valid(dy,dx,x,y,n,w,visible))continue;
                int e=partition_frac::score(src,ref,w,h,visible,x,y,n,dy,dx,tmp,sums,nullptr);
                if(partition_frac::less(e,dy,dx,le,ly,lx)){le=e;ly=dy;lx=dx;}
            }
            if(le!=2147483647){cy=ly;cx=lx;}
            // If no valid neighbor, current remains unchanged. Its score
            // cannot improve the best already visited in the prior step.
            if((cy||cx)&&le!=2147483647&&partition_frac::less(le,cy,cx,be,by,bx)){be=le;by=cy;bx=cx;}
        }
    }
    if(t==0){o[0]=sy;o[1]=sx;o[2]=by;o[3]=bx;o[4]=se;o[5]=be;}
    if(by%16||bx%16)partition_frac::score(src,ref,w,h,visible,x,y,n,by,bx,tmp,sums,prediction+leaf*6144);
}

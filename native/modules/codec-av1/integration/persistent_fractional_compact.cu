// Append to the exact pinned SM70 base. Identical search; compact payload only.
extern "C" __global__ void partition_refine16_packed(const unsigned char* src,const unsigned char* ref,
    const int* seeds,int* results,unsigned char* prediction,unsigned int* cursor,int w,int h,int visible,int first){
    int leaf=first+blockIdx.x,sb=leaf/5,part=leaf%5,n=part?32:64;
    int x=64*(sb%(w/64))+(part?32*((part-1)%2):0),y=64*(sb/(w/64))+(part?32*((part-1)/2):0);
    int* o=results+7*leaf;int t=threadIdx.x;
    if((y/64+1)*64>visible){if(t==0){for(int i=0;i<7;i++)o[i]=0;o[4]=-1;o[5]=-1;o[6]=-1;}return;}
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
    __shared__ unsigned int offset;
    const bool fractional=by%16||bx%16;
    if(t==0){
        offset=fractional?atomicAdd(cursor,unsigned(n*n*3/2)):0;
        o[0]=sy;o[1]=sx;o[2]=by;o[3]=bx;o[4]=se;o[5]=be;o[6]=fractional?int(offset):-1;
    }
    __syncthreads();
    if(fractional)partition_frac::score(src,ref,w,h,visible,x,y,n,by,bx,tmp,sums,prediction+offset);
}

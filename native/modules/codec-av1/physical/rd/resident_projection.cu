// Appended to the exact B04 sparse kernel and shared subpel_math.h.
// Resident source and committed LAST -> compact projection wire in device memory.
struct R5RegionDesc {int n,q,ordinal,plane,x,y,dx16,dy16;};
extern "C" __global__ void r5_resident_prepare(const unsigned char* source,const unsigned char* reference,
 const R5RegionDesc* descriptors,const unsigned* offsets,unsigned char* in,unsigned char* out,unsigned count,unsigned hash_tail){
    unsigned b=blockIdx.x,t=threadIdx.x;if(b>=count)return;
    auto d=descriptors[b];int n=d.n,scale=d.plane?2:1,w=640/scale,h=384/scale;
    int off=d.plane==0?0:d.plane==1?640*384:640*384*5/4;
    int ix=frac::floor_div(d.dx16,16),iy=frac::floor_div(d.dy16,16);
    int fx=d.dx16-16*ix,fy=d.dy16-16*iy;
    int* a=reinterpret_cast<int*>(in+offsets[b*2]);
    unsigned char* src=reinterpret_cast<unsigned char*>(a+20);unsigned char* pred=src+n*n;
    if(t==0){a[0]=n;a[1]=d.q;a[2]=d.ordinal;for(int j=3;j<20;++j)a[j]=0;}
    for(unsigned i=t;i<unsigned(n*n);i+=blockDim.x){
        int x=int(i)%n,y=int(i)/n;
        src[i]=source[off+(d.y+y)*w+d.x+x];
        int tmp[8];
        for(int k=0;k<8;++k)tmp[k]=frac::horizontal(reference+off+frac::clip(d.y+iy+y+k-3,h-1)*w,w,d.x+ix+x,fx);
        pred[i]=frac::vertical(tmp,1,fy);
    }
    __syncthreads();
    if(t==0){
        unsigned a_hash=2166136261u,b_hash=2166136261u;
        for(int i=0;i<n*n;++i){a_hash=(a_hash^src[i])*16777619u;b_hash=(b_hash^pred[i])*16777619u;}
        auto* hashes=reinterpret_cast<unsigned*>(out+hash_tail+8*b);hashes[0]=a_hash;hashes[1]=b_hash;
    }
}

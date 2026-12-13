// Explicit research adapter for the existing P result wire.
// One CTA per immutable region. Old wire: header, DC, AC0, AC1, zero.
// New wire: identical 116-byte header, AC0, AC1. No numeric or RD change.
extern "C" __global__ void compact_inter_return(
    const unsigned char* full,const unsigned* descriptors,
    unsigned char* compact,unsigned count){
    const unsigned i=blockIdx.x;
    if(i>=count)return;
    const unsigned* d=descriptors+3*i;
    const unsigned from=d[0],to=d[1],nn=d[2];
    if(nn!=256&&nn!=1024&&nn!=4096)return;
    // All headers and pixel extents are word aligned by host construction.
    const unsigned* src=(const unsigned*)(full+from);
    unsigned* dst=(unsigned*)(compact+to);
    for(unsigned k=threadIdx.x;k<29;k+=blockDim.x)dst[k]=src[k];
    for(unsigned k=threadIdx.x;k<nn/2;k+=blockDim.x)
        dst[29+k]=src[29+nn/4+k];
}

// Same score semantics as the existing host selector; two candidates
// per group, stable first-on-tie. Input descriptors/recon immutable.
// Output regions are disjoint; summaries remain intact for host validation.
extern "C" __global__ void adaptive_select_best_pair(
    const unsigned* desc,const unsigned* summary,const unsigned char* recon,
    unsigned char* selected,unsigned groups){
    unsigned i=blockIdx.x;if(i>=groups)return;
    unsigned a=2*i,b=a+1;
    const unsigned* h=desc+8*a;
    unsigned n=desc[h[0]/4],pixels=n*n;
    if(summary[3*a]!=a||summary[3*b]!=b||summary[3*a+1]||summary[3*b+1]||
        summary[3*a+2]>pixels*65025u||summary[3*b+2]>pixels*65025u)return;
    unsigned winner=summary[3*b+2]<summary[3*a+2]?b:a;
    unsigned src=desc[8*winner+3],dst=h[3]/2;
    for(unsigned j=threadIdx.x;j<pixels;j+=blockDim.x)selected[dst+j]=recon[src+j];
}

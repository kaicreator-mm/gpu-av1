// Test-only ABI fixture. NOT an AV1 inverse transform implementation.
// Exercises real CPU affinity, per-worker ScoreWork, both hypotheses,
// and output publication using a simple independently checked function.
#include <algorithm>
#include <sched.h>
extern "C" int inverse_native_on_cpu(const int* in,int* out,unsigned count,int cpu){
    if(sched_getcpu()!=cpu)return 1;
    for(unsigned i=0;i<count;++i){
        auto* a=in+i*5123;auto* b=out+i*9218;
        const int n=a[0];if((n!=16&&n!=32&&n!=64)||a[1]!=208)return 2;
        b[0]=a[2];b[1]=0;
        for(int j=0;j<n*n;++j)b[5122+j]=std::clamp(a[1027+j]+(i?3:-3),0,255);
    }
    return 0;
}

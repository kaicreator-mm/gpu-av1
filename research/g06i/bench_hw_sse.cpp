// Compile against the same native library. CPU process time, not encode speed.
#include <cstdint>
#include <ctime>
#include <cstdio>
#include <array>
#include <cstdlib>
extern "C" unsigned hw_cpu_features();
extern "C" int byte_sse(int,const unsigned char*,const unsigned char*,std::int64_t*);
extern "C" int byte_sse_avx2(int,const unsigned char*,const unsigned char*,std::int64_t*);
using Fn=int(*)(int,const unsigned char*,const unsigned char*,std::int64_t*);
int main(){
    if(!(hw_cpu_features()&1))return 2;
    std::array<unsigned char,4096> a{},b{};
    for(unsigned i=0;i<a.size();++i){a[i]=(i*37+13)%256;b[i]=(i*91+25)%256;}
    constexpr int count=200000;
    for(int n:{16,32,64}){
        std::int64_t expected=0;
        for(int i=0;i<n*n;++i){int d=int(a[i])-int(b[i]);expected+=d*d;}
        for(int arm:{0,1,1,0}){
            Fn f=arm?byte_sse_avx2:byte_sse;std::int64_t sum=0,result=0;
            auto t=std::clock();
            for(int i=0;i<count;++i){if(f(n,a.data(),b.data(),&result)||result!=expected)return 3;sum+=result;}
            double ms=1000.0*(std::clock()-t)/CLOCKS_PER_SEC;
            std::printf("%d,%s,%d,%.6f,%lld\n",n,arm?"avx2":"reference",count,ms,(long long)sum);
        }
    }
}

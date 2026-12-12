// A01 CPU-only hotspot probe: exact byte-domain inter DC candidate search.
// Standalone; no production ABI, GPU launch, or codec policy change.
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <random>
#include <tuple>
#include <vector>
#include <immintrin.h>
using I=std::int64_t;
using Pair=std::array<int,2>;
using Result=std::pair<int,I>;
struct Case {int n;std::vector<uint8_t> a,b;std::vector<Pair> pairs;};
static auto key(I e,Pair p){return std::tuple<I,int,int,int>{e,std::abs(p[1]),p[1],p[0]};}
[[gnu::noinline]] static Result reference(const Case& c){
    int a[4096],b[4096];for(int i=0;i<c.n*c.n;++i){a[i]=c.a[i];b[i]=c.b[i];}
    auto best=key(std::numeric_limits<I>::max(),{0,0});int choice=-1;
    for(size_t j=0;j<c.pairs.size();++j){I e=0;int r=c.pairs[j][0];
        for(int i=0;i<c.n*c.n;++i){I d=I(a[i])-std::clamp(I(b[i])+r,I(0),I(255));e+=d*d;}
        auto v=key(e,c.pairs[j]);if(v<best){best=v;choice=int(j);}
    }return {choice,std::get<0>(best)};
}
[[gnu::target("avx2"),gnu::noinline]] static Result direct(const Case& c){
    auto best=key(std::numeric_limits<I>::max(),{0,0});int choice=-1;
    for(size_t j=0;j<c.pairs.size();++j){
        int r=c.pairs[j][0];auto off=_mm256_set1_epi8(static_cast<char>(std::min(255,std::abs(r))));
        auto acc=_mm256_setzero_si256();auto zero=_mm256_setzero_si256();
        for(int i=0;i<c.n*c.n;i+=32){
            auto a=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(c.a.data()+i));
            auto b=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(c.b.data()+i));
            b=r<0?_mm256_subs_epu8(b,off):_mm256_adds_epu8(b,off);
            auto lo=_mm256_sub_epi16(_mm256_unpacklo_epi8(a,zero),_mm256_unpacklo_epi8(b,zero));
            auto hi=_mm256_sub_epi16(_mm256_unpackhi_epi8(a,zero),_mm256_unpackhi_epi8(b,zero));
            acc=_mm256_add_epi32(acc,_mm256_madd_epi16(lo,lo));acc=_mm256_add_epi32(acc,_mm256_madd_epi16(hi,hi));
        }
        alignas(32) int32_t lanes[8];_mm256_store_si256(reinterpret_cast<__m256i*>(lanes),acc);I e=0;for(auto v:lanes)e+=v;
        auto v=key(e,c.pairs[j]);if(v<best){best=v;choice=int(j);}
    }return {choice,std::get<0>(best)};
}
int main(){
    __builtin_cpu_init();if(!__builtin_cpu_supports("avx2")){std::cerr<<"AVX2 unavailable\n";return 77;}
    std::mt19937 rng(208);std::vector<Case> cases;unsigned long long checksum=0;
    for(int n:{16,32,64})for(int k=0;k<2000;++k){
        Case c{n,std::vector<uint8_t>(n*n),std::vector<uint8_t>(n*n),{}};
        for(int i=0;i<n*n;++i){c.a[i]=rng()%256;c.b[i]=rng()%256;}
        if(k%8==0){std::fill(c.a.begin(),c.a.end(),255);std::fill(c.b.begin(),c.b.end(),0);}
        if(k%8==1){std::fill(c.a.begin(),c.a.end(),0);std::fill(c.b.begin(),c.b.end(),255);}
        const unsigned count=1+rng()%6;
        for(unsigned j=0;j<count;++j){int r=int(rng()%32768)-16384,q=int(rng()%2047)-1023;if(k%4==2)r=int(rng()%511)-255;c.pairs.push_back({r,q});}
        if(k>=1000){
            int sa=0,sb=0;for(int i=0;i<n*n;++i){sa+=c.a[i];sb+=c.b[i];}
            int center=(sa-sb)/(n*n);c.pairs.clear();
            for(int j=-2;j<=2;++j)c.pairs.push_back({center+2*j,center+j});
            c.pairs.push_back({0,0});
        }
        if(k<1000&&k%8==3)c.pairs={{255,1},{16383,-1},{255,-1},{255,-1},{-16384,0},{0,0}};
        if(reference(c)!=direct(c)){std::cerr<<"mismatch "<<n<<":"<<k<<"\n";return 1;}cases.push_back(std::move(c));
    }
    auto run=[&](auto fn){auto t=std::chrono::steady_clock::now();unsigned long long check=0;
        for(int repeat=0;repeat<8;++repeat)for(const auto& c:cases){auto [j,e]=fn(c);check+=static_cast<unsigned long long>(e)+j;}
        auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-t).count();checksum=check;return ns;};
    std::vector<long long> a,b;for(int i=0;i<5;++i){unsigned long long ca,cb;if(i%2){b.push_back(run(direct));cb=checksum;a.push_back(run(reference));ca=checksum;}else{a.push_back(run(reference));ca=checksum;b.push_back(run(direct));cb=checksum;}if(ca!=cb)return 2;}
    std::sort(a.begin(),a.end());std::sort(b.begin(),b.end());std::cout<<"cases="<<cases.size()<<" iterations_per_arm="<<8*cases.size()<<" reference_median_ns="<<a[2]<<" direct_median_ns="<<b[2]<<" ratio="<<double(a[2])/b[2]<<" checksum="<<checksum<<"\n";
}

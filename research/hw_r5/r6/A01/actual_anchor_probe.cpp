// Full exact anchor candidate parity against the actual pinned native ABI.
#define main synthetic_projection_main
#include "projection_probe.cpp"
#undef main
#include <fstream>
#include <dlfcn.h>
#include <tuple>
#include <limits>
using AnchorFn=int(*)(int,const unsigned char*,const unsigned char*,const int*,int,const int*,const I*,int*,I*,unsigned char*,int*);
template<class T>static void read(std::ifstream& f,T* p,size_t n){if(!f.read(reinterpret_cast<char*>(p),std::streamsize(sizeof(T)*n)))throw std::runtime_error("fixture truncated");}
[[gnu::target("avx2")]] static std::pair<int,I> dc(const Case& c,const std::vector<int>& pairs){
 auto best=std::tuple<I,int,int,int>{INT64_MAX,0,0,0};int choice=-1;
 for(size_t j=0;j<pairs.size()/2;j++){int r=pairs[2*j],q=pairs[2*j+1];if(r<-16384||r>16383||q<-1023||q>1023)throw std::runtime_error("DC domain");auto off=_mm256_set1_epi8(static_cast<char>(std::min(255,std::abs(r))));auto acc=_mm256_setzero_si256(),zero=acc;
 for(size_t i=0;i<c.a.size();i+=32){auto a=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(c.a.data()+i));auto b=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(c.b.data()+i));b=r<0?_mm256_subs_epu8(b,off):_mm256_adds_epu8(b,off);auto lo=_mm256_sub_epi16(_mm256_unpacklo_epi8(a,zero),_mm256_unpacklo_epi8(b,zero));auto hi=_mm256_sub_epi16(_mm256_unpackhi_epi8(a,zero),_mm256_unpackhi_epi8(b,zero));acc=_mm256_add_epi32(acc,_mm256_madd_epi16(lo,lo));acc=_mm256_add_epi32(acc,_mm256_madd_epi16(hi,hi));}
 alignas(32) int32_t lanes[8];_mm256_store_si256(reinterpret_cast<__m256i*>(lanes),acc);I e=0;for(int v:lanes)e+=v;auto key=std::tuple<I,int,int,int>{e,std::abs(q),q,r};if(key<best){best=key;choice=int(j);}}
 return {choice,std::get<0>(best)};
}
int main(int argc,char**argv){
 try{if(argc!=3)return 2;__builtin_cpu_init();if(!__builtin_cpu_supports("avx2"))return 77;
 void* lib=dlopen(argv[2],RTLD_NOW|RTLD_LOCAL);if(!lib)throw std::runtime_error(dlerror());auto anchor=reinterpret_cast<AnchorFn>(dlsym(lib,"inter_anchor_avx2"));if(!anchor)throw std::runtime_error("missing native anchor");
 std::ifstream f(argv[1],std::ios::binary);char magic[8];read(f,magic,8);if(std::string(magic,8)!="ACBASIS1")return 3;uint32_t tables;read(f,&tables,1);if(tables!=24)return 3;size_t cases=0;
 for(uint32_t t=0;t<tables;t++){uint32_t meta[3];read(f,meta,3);int n=int(meta[1]),count=n*n;if(meta[0]!=128+16*(t/3)||n!=16*(1<<(t%3))||meta[2]!=64)return 3;std::vector<int> vals(15*count);std::array<I,15> norms;read(f,vals.data(),vals.size());read(f,norms.data(),15);Basis bs(n,vals);if(bs.norm!=norms)return 3;
 for(uint32_t j=0;j<meta[2];j++){Case c{std::vector<uint8_t>(count),std::vector<uint8_t>(count)};read(f,c.a.data(),count);read(f,c.b.data(),count);uint32_t pc;read(f,&pc,1);if(pc<1||pc>6)return 3;std::vector<int> pairs(2*pc);read(f,pairs.data(),pairs.size());int chosen=-1;I error=-1;Out out{};std::vector<uint8_t> recon(count);if(anchor(n,c.a.data(),c.b.data(),pairs.data(),int(pc),vals.data(),norms.data(),&chosen,&error,recon.data(),out.data()))return 4;
 auto [select,sse]=dc(c,pairs);if(select<0||select!=chosen||sse!=error)return 5;Case candidate=c;int r=pairs[2*select];I check=0;for(int k=0;k<count;k++){candidate.b[k]=uint8_t(std::clamp(int(c.b[k])+r,0,255));I d=I(c.a[k])-candidate.b[k];check+=d*d;}if(candidate.b!=recon||check!=sse||packed(bs,candidate)!=out||scalar(bs,candidate)!=out)return 6;cases++;}
 std::cout<<"q="<<meta[0]<<" n="<<n<<" exact="<<meta[2]<<'\n';}
 if(f.peek()!=EOF)return 7;dlclose(lib);std::cout<<"full_anchor_exact="<<cases<<'\n';return cases==1536?0:8;
 }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 9;}
}

// Full exact anchor candidate parity against the actual pinned native ABI.
#include <array>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>
#include <memory>
using I=int64_t;
using Out=std::array<int,15>;
struct Case{std::vector<uint8_t>a,b;};
#include <fstream>
#include <dlfcn.h>
#include <tuple>
#include <limits>
using AnchorFn=int(*)(int,const unsigned char*,const unsigned char*,const int*,int,const int*,const I*,int*,I*,unsigned char*,int*);
template<class T>static void read(std::ifstream& f,T* p,size_t n){if(!f.read(reinterpret_cast<char*>(p),std::streamsize(sizeof(T)*n)))throw std::runtime_error("fixture truncated");}
int main(int argc,char**argv){
 try{if(argc!=4)return 2;__builtin_cpu_init();if(!__builtin_cpu_supports("avx2"))return 77;
 void* lib=dlopen(argv[2],RTLD_NOW|RTLD_LOCAL);if(!lib)throw std::runtime_error(dlerror());auto anchor=reinterpret_cast<AnchorFn>(dlsym(lib,"inter_anchor_avx2"));if(!anchor)throw std::runtime_error("missing native anchor");
 void* cand=dlopen(argv[3],RTLD_NOW|RTLD_LOCAL);if(!cand)throw std::runtime_error(dlerror());
 using Create=void*(*)(int,int,const int*,const I*);using Destroy=void(*)(void*);using Run=int(*)(const void*,int,int,const uint8_t*,const uint8_t*,const int*,int,int*,I*,uint8_t*,int*);
 auto create=reinterpret_cast<Create>(dlsym(cand,"r6_anchor_plan_create"));auto destroy=reinterpret_cast<Destroy>(dlsym(cand,"r6_anchor_plan_destroy"));auto run=reinterpret_cast<Run>(dlsym(cand,"r6_anchor_inter"));if(!create||!destroy||!run)return 3;
 std::ifstream f(argv[1],std::ios::binary);char magic[8];read(f,magic,8);if(std::string(magic,8)!="ACBASIS1")return 3;uint32_t tables;read(f,&tables,1);if(tables!=24)return 3;size_t cases=0;
 for(uint32_t t=0;t<tables;t++){uint32_t meta[3];read(f,meta,3);int n=int(meta[1]),count=n*n;if(meta[0]!=128+16*(t/3)||n!=16*(1<<(t%3))||meta[2]!=64)return 3;std::vector<int> vals(15*count);std::array<I,15> norms;read(f,vals.data(),vals.size());read(f,norms.data(),15);std::unique_ptr<void,Destroy> plan(create(n,int(meta[0]),vals.data(),norms.data()),destroy);if(!plan)return 3;auto bad=norms;bad[0]++;if(void* p=create(n,int(meta[0]),vals.data(),bad.data())){destroy(p);return 3;}
 for(uint32_t j=0;j<meta[2];j++){Case c{std::vector<uint8_t>(count),std::vector<uint8_t>(count)};read(f,c.a.data(),count);read(f,c.b.data(),count);uint32_t pc;read(f,&pc,1);if(pc<1||pc>6)return 3;std::vector<int> pairs(2*pc);read(f,pairs.data(),pairs.size());int chosen=-1;I error=-1;Out out{};std::vector<uint8_t> recon(count);if(anchor(n,c.a.data(),c.b.data(),pairs.data(),int(pc),vals.data(),norms.data(),&chosen,&error,recon.data(),out.data()))return 4;
 int select=-1;I sse=-1;Out ac{};std::vector<uint8_t> got(count);
 if(run(plan.get(),n,int(meta[0]),c.a.data(),c.b.data(),pairs.data(),int(pc),&select,&sse,got.data(),ac.data())||select!=chosen||sse!=error||got!=recon||ac!=out)return 6;
 if(j==0){auto keep=got;auto saved=ac;int badchoice=select;I badsse=sse;if(!run(plan.get(),n,int(meta[0])+16,c.a.data(),c.b.data(),pairs.data(),int(pc),&badchoice,&badsse,got.data(),ac.data())||got!=keep||ac!=saved||badchoice!=select||badsse!=sse)return 8;auto invalid=pairs;invalid[0]=16384;if(!run(plan.get(),n,int(meta[0]),c.a.data(),c.b.data(),invalid.data(),int(pc),&badchoice,&badsse,got.data(),ac.data())||got!=keep||ac!=saved||badchoice!=select||badsse!=sse)return 8;}
 cases++;}
 std::cout<<"q="<<meta[0]<<" n="<<n<<" exact="<<meta[2]<<'\n';}
 if(f.peek()!=EOF)return 7;
 dlclose(cand);dlclose(lib);std::cout<<"full_anchor_exact="<<cases<<'\n';return cases==1536?0:8;
 }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 9;}
}

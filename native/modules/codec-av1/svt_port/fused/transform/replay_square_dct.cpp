// Native capture comparison, not a substitute for actual capture execution.
#include "square_dct_generated.hpp"
#include <array>
#include <fstream>
#include <cstdio>
#include <stdexcept>
#include <cstdint>
template<class T>void take(std::ifstream& f,T*p,size_t n){if(!f.read(reinterpret_cast<char*>(p),n*sizeof(T)))throw std::runtime_error("truncated");}
int main(int argc,char**argv){try{
 uint64_t all=0,bad=0;
 for(int j=1;j<argc;j++){
 std::ifstream f(argv[j],std::ios::binary|std::ios::ate);if(!f)throw std::runtime_error("open");
 auto end=f.tellg();if(end<std::streamoff(132))throw std::runtime_error("footer");auto stop=end-std::streamoff(132);f.seekg(0);
 uint64_t count[16]={};
 while(f.tellg()<stop){
 uint64_t id;std::array<uint32_t,8>h;take(f,&id,1);take(f,h.data(),8);
 if(h[0]!=0x54583932u||h[1]!=1||h[2]>3||h[3]>3||h[4]!=(4u<<h[2]))throw std::runtime_error("header");
 unsigned n=h[4];std::array<int16_t,1024>r{};std::array<int32_t,1024>expected{},out{},scratch{};
 take(f,r.data(),n*n);take(f,expected.data(),n*n);
 r9tx::transform(r.data(),n,n,h[3],out.data(),scratch.data());
 ++all;++count[h[2]*4+h[3]];
 for(unsigned k=0;k<n*n;k++)if(out[k]!=expected[k]){if(bad<8)printf("MISMATCH id=%llu n=%u shape=%u k=%u got=%d expected=%d\n",(unsigned long long)id,n,h[3],k,out[k],expected[k]);++bad;}
 }
 if(f.tellg()!=stop)throw std::runtime_error("record boundary");
 uint32_t magic;uint64_t totals[16];take(f,&magic,1);take(f,totals,16);if(magic!=0x544f544cu)throw std::runtime_error("footer");
 for(unsigned i=0;i<16;i++){if(count[i]>totals[i])throw std::runtime_error("count");if(totals[i])printf("size=%u shape=%u sampled=%llu total=%llu\n",4u<<(i/4),i%4,(unsigned long long)count[i],(unsigned long long)totals[i]);}
 }
 printf("NATIVE_DCT_REPLAY snapshots=%llu mismatched_coeffs=%llu\n",(unsigned long long)all,(unsigned long long)bad);return all&&!bad?0:3;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}

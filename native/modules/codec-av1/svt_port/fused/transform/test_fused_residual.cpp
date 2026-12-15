// Join independently captured real native records by exact coefficient vector
// and square DCT size, not by approximate frame/task IDs. This establishes
// compositional equivalence, not original live task pairing.
#include "fused_residual.hpp"
#include <fstream>
#include <vector>
#include <array>
#include <map>
#include <stdexcept>
#include <cstdio>
static void need(bool b,const char*s){if(!b)throw std::runtime_error(s);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
struct Residual{uint32_t n,shape;std::vector<int16_t> data;};
int main(int argc,char**argv){try{
 need(argc==3,"usage: test transform.bin quant.bin");
 std::ifstream t(argv[1],std::ios::binary|std::ios::ate);need(bool(t),"open transform");
 auto end=t.tellg();need(end>=std::streamoff(132),"footer");auto stop=end-std::streamoff(132);t.seekg(0);
 std::map<std::pair<uint32_t,std::vector<TranLow>>,Residual> by_coeff;
 while(t.tellg()<stop){
  uint64_t id;std::array<uint32_t,8>h;get(t,&id,1);get(t,h.data(),8);
  need(h[0]==0x54583932u&&h[1]==1&&h[2]<4&&h[3]<4&&h[4]==(4u<<h[2]),"transform header");
  unsigned n=h[4],z=n*n;Residual r{n,h[3],std::vector<int16_t>(z)};std::vector<TranLow>c(z);
  get(t,r.data.data(),z);get(t,c.data(),z);by_coeff.try_emplace({h[2],std::move(c)},std::move(r));
 }
 need(t.tellg()==stop,"boundary");uint32_t magic;uint64_t totals[16];get(t,&magic,1);get(t,totals,16);need(magic==0x544f544cu,"footer");
 std::ifstream f(argv[2],std::ios::binary);need(bool(f),"open quant");unsigned nmatch=0,nonzero=0,zero=0;uint64_t coeffs=0;
 while(f.peek()!=EOF){
  uint64_t id;std::array<uint32_t,30>h;get(f,&id,1);get(f,h.data(),30);
  need(h[0]==0x46553931u&&h[1]==1&&h[2]>0&&h[2]<=1024&&h[25]==sizeof(LvMapCoeffCost)&&h[26]==sizeof(LvMapEobCost),"quant header");
  unsigned z=h[2];QuantParams p;get(f,&p,1);std::vector<TranLow>c(z),out(z),scratch(z),q(z),d(z),qe(z),de(z);std::vector<int16_t>scan(z);LvMapCoeffCost cost;LvMapEobCost ec;
  get(f,c.data(),z);get(f,scan.data(),z);get(f,&cost,1);get(f,&ec,1);get(f,qe.data(),z);get(f,de.data(),z);
  if(h[6]!=0||h[5]>=4)continue;
  auto it=by_coeff.find({h[5],c});if(it==by_coeff.end())continue;
  auto&r=it->second;need(r.n*r.n==z,"square size");
  FuseJob j{{z,0,h[5],h[6],h[7],h[8],h[9],h[10],h[11],h[12],h[13],int32_t(h[14]),int32_t(h[15]),h[16],h[17],h[18],0,h[19]},h[20],h[21],h[22],h[23],h[24]};
  auto o=fuse_residual(j,p,r.data.data(),r.n,r.n,r.shape,out.data(),scratch.data(),q.data(),d.data(),scan.data(),&cost,&ec);
  need(out==c&&q==qe&&d==de&&o.initial_eob==h[3]&&o.eob==h[4]&&o.perform_rdoq==h[27]&&o.pre_rdoq_eob==h[28]&&o.cul==h[29],"fused mismatch");
  ++nmatch;coeffs+=z;nonzero+=o.eob!=0;zero+=o.eob==0;
 }
 need(nmatch>0,"empty join");printf("RESIDUAL_CHAIN_EXACT %u/%u coeffs=%llu nonzero=%u zero=%u\n",nmatch,nmatch,(unsigned long long)coeffs,nonzero,zero);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}

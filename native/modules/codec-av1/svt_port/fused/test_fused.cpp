#include "fused_coeff.hpp"
#include <fstream>
#include <vector>
#include <array>
#include <stdexcept>
#include <cstdio>
static void need(bool b,const char*s){if(!b)throw std::runtime_error(s);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
int main(int argc,char**argv){try{
 unsigned total=0,fp=0,regular=0,zero=0,gate=0,fast=0,changed=0,cul=0,inter=0;uint64_t bytes=0,coeffs=0;
 for(int k=1;k<argc;k++){std::ifstream f(argv[k],std::ios::binary);need(bool(f),"open");
 while(f.peek()!=EOF){
  uint64_t id;std::array<uint32_t,30>h;get(f,&id,1);get(f,h.data(),h.size());
  need(h[0]==0x46553931&&h[1]==1&&h[2]>0&&h[2]<=1024&&h[25]==sizeof(LvMapCoeffCost)&&h[26]==sizeof(LvMapEobCost),"header");
  unsigned z=h[2];QuantParams p;get(f,&p,1);std::vector<TranLow>c(z),q(z),d(z),qe(z),de(z);std::vector<int16_t>scan(z);LvMapCoeffCost cost;LvMapEobCost ec;
  get(f,c.data(),z);get(f,scan.data(),z);get(f,&cost,1);get(f,&ec,1);get(f,qe.data(),z);get(f,de.data(),z);
  FuseJob j{{z,0,h[5],h[6],h[7],h[8],h[9],h[10],h[11],h[12],h[13],int32_t(h[14]),int32_t(h[15]),h[16],h[17],h[18],0,h[19]},h[20],h[21],h[22],h[23],h[24]};
  need(j.txb.tx_size<19&&j.txb.tx_type<16&&j.txb.plane<2&&j.txb.is_inter<2&&j.txb.txb_skip_context>=0&&j.txb.txb_skip_context<13&&j.txb.dc_sign_context>=0&&j.txb.dc_sign_context<3&&j.tx_pixels>0&&j.txb.shift<=2,"context");
  auto o=fuse(j,p,c.data(),q.data(),d.data(),scan.data(),&cost,&ec);
  if(o.initial_eob!=h[3]||o.eob!=h[4]||o.perform_rdoq!=h[27]||o.pre_rdoq_eob!=h[28]||o.cul!=h[29]||q!=qe||d!=de){fprintf(stderr,"mismatch id=%llu n=%u fp=%u init=%u/%u pre=%u/%u final=%u/%u gate=%u/%u cul=%u/%u\n",(unsigned long long)id,z,j.fp,o.initial_eob,h[3],o.pre_rdoq_eob,h[28],o.eob,h[4],o.perform_rdoq,h[27],o.cul,h[29]);return 3;}
  ++total;fp+=j.fp!=0;regular+=!j.fp;zero+=!o.initial_eob;gate+=!o.perform_rdoq;fast+=o.perform_rdoq&&o.initial_eob&&o.initial_eob*100/j.tx_pixels>=j.eob_fast_th;changed+=o.eob!=o.pre_rdoq_eob;cul+=j.update_context!=0;inter+=j.txb.is_inter;coeffs+=z;bytes+=z*8;
 }}
 need(total>0,"empty");printf("FUSED_CHAIN_EXACT %u/%u coeffs=%llu fp=%u regular=%u zero=%u gate=%u fast_pre=%u changed_eob=%u context=%u inter=%u intermediate_q_dq_bytes=%llu\n",total,total,(unsigned long long)coeffs,fp,regular,zero,gate,fast,changed,cul,inter,(unsigned long long)bytes);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}

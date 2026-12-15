#include "rdoq_generated.hpp"
#include <fstream>
#include <vector>
#include <array>
#include <cstdio>
#include <stdexcept>
static void need(bool b,const char*s){if(!b)throw std::runtime_error(s);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
int main(int argc,char**argv){try{
 unsigned n=0,changed=0,fast=0;
 for(int k=1;k<argc;k++){std::ifstream f(argv[k],std::ios::binary);need(bool(f),"open");
 while(f.peek()!=EOF){uint64_t id;std::array<uint32_t,27>h;get(f,&id,1);get(f,h.data(),27);
 need(h[0]==0x54583931&&h[1]==1&&h[2]<=1024&&h[3]>0&&h[3]<=h[2]&&h[24]==sizeof(LvMapCoeffCost)&&h[25]==sizeof(LvMapEobCost),"header");
 unsigned z=h[2];std::vector<int32_t>c(z),q(z),d(z),qe(z),de(z);std::vector<int16_t>scan(z);std::vector<uint8_t>iq(z);int16_t dq[2];LvMapCoeffCost cost;LvMapEobCost ec;
 get(f,c.data(),z);get(f,q.data(),z);get(f,d.data(),z);get(f,scan.data(),z);get(f,dq,2);get(f,iq.data(),z);get(f,&cost,1);get(f,&ec,1);get(f,qe.data(),z);get(f,de.data(),z);
 Txb j{z,h[3],h[5],h[6],h[7],h[8],h[9],h[10],h[11],h[12],h[13],int32_t(h[14]),int32_t(h[15]),h[16],h[17],h[18],h[19],h[26]};uint16_t e=j.eob;
 need(j.tx_size<19&&j.tx_type<16&&j.plane<2&&j.is_inter<2&&j.txb_skip_context>=0&&j.txb_skip_context<13&&j.dc_sign_context>=0&&j.dc_sign_context<3,"context");
 optimize(j,c.data(),q.data(),d.data(),&e,scan.data(),dq,j.has_iq?iq.data():nullptr,&cost,&ec);
 if(e!=h[4]||q!=qe||d!=de){fprintf(stderr,"mismatch id=%llu n=%u eob=%u vs %u plane=%u tx=%u type=%u\n",(unsigned long long)id,z,e,h[4],j.plane,j.tx_size,j.tx_type);return 3;}
 n++;changed+=e!=h[3];fast+=j.fast;
 }}printf("FULL_OPTIMIZE_B_EXACT %u/%u changed_eob=%u fast=%u\n",n,n,changed,fast);need(n>0,"empty");return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}

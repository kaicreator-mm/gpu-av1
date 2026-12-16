// Diagnostic replay of original native decision accumulators and CUL.
#include "rdoq_audit.hpp"
#include <array>
#include <fstream>
#include <vector>
#include <cstdio>
#include <stdexcept>
static void need(bool b,const char*s){if(!b)throw std::runtime_error(s);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
int main(int argc,char**argv){try{
 need(argc==3,"two audit captures required");unsigned total=0,phases[4]={},contexts=0,changed=0;size_t coeffs=0;
 for(int k=1;k<3;++k){std::ifstream f(argv[k],std::ios::binary);need(bool(f),"open");unsigned count=0;
 while(f.peek()!=EOF){uint64_t id;std::array<uint32_t,27>h;get(f,&id,1);get(f,h.data(),27);
 need(h[0]==0x54583931&&h[1]==2&&h[2]>0&&h[2]<=1024&&h[3]>0&&h[3]<=h[2]&&h[24]==sizeof(LvMapCoeffCost)&&h[25]==sizeof(LvMapEobCost),"header");
 unsigned z=h[2];std::vector<int32_t>c(z),q(z),d(z),qe(z),de(z);std::vector<int16_t>scan(z);std::vector<uint8_t>iq(z);int16_t dq[2];LvMapCoeffCost cost;LvMapEobCost ec;
 get(f,c.data(),z);get(f,q.data(),z);get(f,d.data(),z);get(f,scan.data(),z);get(f,dq,2);get(f,iq.data(),z);get(f,&cost,1);get(f,&ec,1);get(f,qe.data(),z);get(f,de.data(),z);
 RdAudit expected{},actual{};uint8_t native_cul;get(f,&expected.phase,1);get(f,&expected.rate,1);get(f,&expected.partial_dist,1);get(f,&expected.rdmult,1);get(f,&native_cul,1);
 Txb j{z,h[3],h[5],h[6],h[7],h[8],h[9],h[10],h[11],h[12],h[13],int32_t(h[14]),int32_t(h[15]),h[16],h[17],h[18],h[19],h[26]};
 need(j.tx_size<19&&j.tx_type<16&&j.plane<2&&j.is_inter<2&&j.txb_skip_context>=0&&j.txb_skip_context<13&&j.dc_sign_context>=0&&j.dc_sign_context<3,"context");
 std::array<bool,1024>seen{};for(auto v:scan){need(v>=0&&unsigned(v)<z&&!seen[v],"scan");seen[v]=true;}
 uint16_t e=j.eob;optimize(j,c.data(),q.data(),d.data(),&e,scan.data(),dq,j.has_iq?iq.data():nullptr,&cost,&ec,&actual);
 need(e==h[4]&&q==qe&&d==de,"coeff output");
 if(actual.phase!=expected.phase||actual.rate!=expected.rate||actual.partial_dist!=expected.partial_dist||actual.rdmult!=expected.rdmult){fprintf(stderr,"audit mismatch id=%llu phase=%d/%d rate=%d/%d dist=%lld/%lld mult=%lld/%lld\n",(unsigned long long)id,actual.phase,expected.phase,actual.rate,expected.rate,(long long)actual.partial_dist,(long long)expected.partial_dist,(long long)actual.rdmult,(long long)expected.rdmult);return 3;}
 unsigned cul=0;for(unsigned i=0;i<e;++i){int v=q[scan[i]];cul+=v<0?-int64_t(v):v;if(cul>=63){cul=63;break;}}if(q[0]<0)cul|=64;else if(q[0]>0)cul+=128;
 need(cul==native_cul,"CUL context");need(actual.phase>0&&actual.phase<4,"phase");++phases[actual.phase];++contexts;changed+=e!=j.eob;coeffs+=z;++count;++total;
 }need(count==255,"panel coverage");printf("RD_AUDIT_PANEL %d exact=%u\n",k,count);}
 need(total==510,"coverage");printf("RD_AUDIT_EXACT %u/%u coeffs=%zu cul=%u early=%u fast_zero=%u complete=%u changed_eob=%u\n",total,total,coeffs,contexts,phases[1],phases[2],phases[3],changed);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}

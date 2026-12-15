#include "fullpel_contract.hpp"
#include <array>
#include <fstream>
#include <vector>
#include <stdexcept>
#include <cstdio>
using namespace r9full;
static void need(bool b,const char*s){if(!b)throw std::runtime_error(s);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
int main(int argc,char**argv){try{
 unsigned n=0,sub=0,full=0,preexisting=0;uint64_t candidates=0;
 for(int j=1;j<argc;j++){
  std::ifstream f(argv[j],std::ios::binary);need(bool(f),"open");
  while(f.peek()!=EOF){
   uint64_t id;std::array<uint32_t,9>h;get(f,&id,1);get(f,h.data(),h.size());
   need(h[0]==0x46503931&&h[1]==1&&h[2]>0&&h[2]<=128&&h[3]>0&&h[3]<=128&&h[7]==h[2]+63&&h[8]==h[3]+63,"header");
   std::array<uint32_t,85>s0,m0,s1,m1;get(f,s0.data(),85);get(f,m0.data(),85);get(f,s1.data(),85);get(f,m1.data(),85);
   std::vector<uint8_t>s(4104),r(h[7]*h[8]+8);get(f,s.data(),s.size());get(f,r.data(),r.size());
   Search q{0,0,64,h[7],h[2],h[3],h[6],int32_t(h[4]),int32_t(h[5])};need(valid(q,s.size(),r.size()),"geometry");
   Best out[85];for(unsigned i=0;i<85;i++)out[i]={s0[i],m0[i]};
   reference(s.data(),r.data(),q,out);
   for(unsigned i=0;i<85;i++)if(out[i].sad!=s1[i]||out[i].mv!=m1[i]){fprintf(stderr,"mismatch id=%llu partition=%u got=%u,%08x expect=%u,%08x\n",(unsigned long long)id,i,out[i].sad,out[i].mv,s1[i],m1[i]);return 3;}
   ++n;if(q.sub)++sub;else ++full;if(s0[84]<=1044480)++preexisting;candidates+=q.sw*q.sh;
  }
 }
 need(n>0,"empty");printf("REAL_FULLPEL_EXACT %u/%u partitions=%u sub=%u full=%u preexisting=%u candidates=%llu\n",n,n,n*85,sub,full,preexisting,(unsigned long long)candidates);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}

// Actual A02 captured HME inputs and outcomes; shared host contract, no GPU claim.
#include "me_contract.hpp"
#include <array>
#include <fstream>
#include <vector>
#include <stdexcept>
#include <cstdio>
using namespace r9me;
static void need(bool b,const char* s){if(!b)throw std::runtime_error(s);}
template<class T>void get(std::ifstream& f,T* p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
int main(int argc,char**argv){try{
 size_t n=0,small=0,large=0;uint64_t candidates=0,pixels=0;
 for(int j=1;j<argc;++j){std::ifstream f(argv[j],std::ios::binary);need(bool(f),"open");
 while(f.peek()!=EOF){
  uint64_t id,sad;std::array<uint32_t,17> h;get(f,&id,1);get(f,h.data(),h.size());get(f,&sad,1);
  need(h[0]==0x4d453931u&&h[1]==1&&h[11]<=4194304&&h[12]<=4194304,"header");
  std::vector<uint8_t>s(h[11]),r(h[12]);get(f,s.data(),s.size());get(f,r.data(),r.size());
  Search q{0,0,h[3],h[4],h[5],h[6],h[7],h[8],h[9],h[10],int32_t(h[13]),int32_t(h[14])};
  need(valid(q,s.size(),r.size()),"geometry");auto o=reference(s.data(),r.data(),q);
  if(o.sad!=sad||o.x!=int32_t(h[15])||o.y!=int32_t(h[16])){
    fprintf(stderr,"mismatch %llu %u %d %d vs %llu %d %d\n",(unsigned long long)id,o.sad,o.x,o.y,(unsigned long long)sad,int32_t(h[15]),int32_t(h[16]));return 3;
  }
  ++n;if(q.sw*q.sh<=64)++small;else ++large;uint64_t c=uint64_t(q.sw)*((q.bw==16&&q.bh<=16&&q.skip)?q.sh/2:q.sh);candidates+=c;pixels+=c*q.bw*q.bh;
 }}
 need(n>0,"empty");
 std::vector<uint8_t> v(4096,7);Search q{0,0,32,32,32,16,8,8,1,1,-11,9};
 need(valid(q,v.size(),v.size()),"no candidate geometry");auto o=reference(v.data(),v.data(),q);need(o.sad==no_sad&&o.x==-11&&o.y==9,"no candidate sentinel");
 q.sh=3;o=reference(v.data(),v.data(),q);need(o.sad==0&&o.x==0&&o.y==1,"skip/tie");
 q.skip=0;o=reference(v.data(),v.data(),q);need(o.sad==0&&o.x==0&&o.y==0,"row major tie");
 q.ro=UINT32_MAX;need(!valid(q,v.size(),v.size()),"overflow");q.ro=0;q.bw=0;need(!valid(q,v.size(),v.size()),"zero shape");
 printf("A02_REAL_HME_REFERENCE_EXACT %zu/%zu small=%zu large=%zu candidates=%llu pixel_diffs=%llu\n",n,n,small,large,(unsigned long long)candidates,(unsigned long long)pixels);
 puts("HOST_CONTRACT_PASS 5/5");return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}

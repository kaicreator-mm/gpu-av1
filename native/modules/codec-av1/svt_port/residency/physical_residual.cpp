// Join independently captured real native records by exact coefficient vector
// and square DCT size, not by approximate frame/task IDs. This establishes
// compositional equivalence, not original live task pairing.
#include "residual_provider.hpp"
#include <iostream>
#include <chrono>
#include <cstdlib>
#include <sys/file.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>
using namespace r9svt;using namespace hetero;
#include <fstream>
#include <vector>
#include <array>
#include <map>
#include <stdexcept>
#include <cstdio>
static void need(bool b,const char*s){if(!b)throw std::runtime_error(s);}
// Same inherited machine leases as the existing physical live entry.
static void held(const char*name,const char*path){
 const char*s=std::getenv(name);need(s&&*s,"missing physical lease fd");char*end=nullptr;long fd=std::strtol(s,&end,10);
 need(end&&!*end&&fd>=3&&fd<1024,"lease fd");struct stat a{},b{};
 need(fstat(int(fd),&a)==0&&stat(path,&b)==0&&S_ISREG(a.st_mode)&&a.st_dev==b.st_dev&&a.st_ino==b.st_ino,"lease identity");
 need(flock(int(fd),LOCK_EX|LOCK_NB)==0,"lease exclusive");
 int check=open(path,O_RDONLY|O_CLOEXEC);need(check>=0,"lease open");int rc=flock(check,LOCK_EX|LOCK_NB),e=errno;close(check);
 need(rc!=0&&(e==EWOULDBLOCK||e==EAGAIN),"lease not held");
}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
struct Residual{uint32_t n,shape;std::vector<int16_t> data;};
int main(int argc,char**argv){try{
 need(argc==4||argc==5,"usage: residual_replay transform.bin quant.bin PTX [isolated-test]");
 bool mock=argc==5;need(!mock||std::string(argv[4])=="isolated-test","mode");
 if(!mock){held("R9_ME_SHARED_FD","/home/cc/.cache/v100-shared-lease/lease.lock");held("R9_ME_PROJECT_FD","/home/cc/build/gpu-av1-physical.lock");}
 CudaDriver api;auto marker=dlsym(api.lib,"r9_fake_residual_capable");need(bool(marker)==mock&&bool(dlsym(api.lib,"r9_fake_live"))==mock,"driver mode");
 auto live=reinterpret_cast<int(*)()>(dlsym(api.lib,"r9_fake_live"));
 if(mock){auto enable=reinterpret_cast<void(*)(int)>(dlsym(api.lib,"r9_fake_transfer"));need(enable&&live,"fake API");enable(1);}
 std::ifstream image(argv[3],std::ios::binary|std::ios::ate);need(bool(image),"PTX open");auto size=image.tellg();need(size>0&&size<16*1024*1024,"PTX size");std::vector<char>ptx(size_t(size)+1);image.seekg(0);need(bool(image.read(ptx.data(),size)),"PTX read");
 unsigned cta=0;if(const char*v=std::getenv("R9_RESIDUAL_CTA")){std::string m(v);need(m=="0"||m=="1"||m=="2","CTA mode");cta=unsigned(m[0]-'0');}const char*symbol=cta==2?"r9_fused_residual_cta_quant":cta==1?"r9_fused_residual_cta":"r9_fused_residual";
 constexpr unsigned cap=16;auto maximum=residual_layout(cap,cap*1024,cap,cap,cap);
 ResourceProfile profile{};profile.snapshot=1;profile.gpu_admitted=true;
 profile.admitted[Resource::device_bytes]=profile.admitted[Resource::pinned_bytes]=maximum.end;
 profile.admitted[Resource::host_bytes]=maximum.end+262144;
 profile.admitted[Resource::task_slots]=profile.admitted[Resource::event_slots]=1;
 std::array<LaneSpec,1>lanes{{{maximum.end,maximum.end}}};std::array<ModuleSpec,1>mods{{{ptx,{symbol}}}};
 auto session=DeviceSession::open(api,1,profile,lanes,{},262144,0,mods);auto provider=session->attach<ResidualProvider>(0,[&](LaneView l){return std::make_unique<ResidualProvider>(api,l,session->function(symbol),cap,cta!=0);});
 CreditLedger ledger(profile.admitted);Id seq=0;
 struct Record{FuseJob job;QuantParams p;Residual residual;std::vector<TranLow>c,q,d;std::vector<int16_t>scan;LvMapCoeffCost cost;LvMapEobCost ec;FuseResult expected;};
 std::vector<Record> pending;pending.reserve(cap);
 uint64_t uploads=0,downloads=0,waves=0,service=0;
 unsigned checked=0;
 auto run=[&]{
  if(pending.empty())return;
  std::vector<ResidualInput> jobs;for(auto&r:pending)jobs.push_back({{r.job,r.p,r.c,{},{},r.scan,&r.cost,&r.ec},r.residual.data,r.residual.n,r.residual.shape});
  ResidualLayout l{};auto start=std::chrono::steady_clock::now();
  auto work=provider->prepare(++seq,jobs,[&](ResidualOutput out){
   size_t off=0;need(out.result.size()==pending.size(),"result extent");
   for(size_t i=0;i<pending.size();++i){auto&r=pending[i];need(std::equal(r.c.begin(),r.c.end(),out.c.begin()+off)&&std::equal(r.q.begin(),r.q.end(),out.q.begin()+off)&&std::equal(r.d.begin(),r.d.end(),out.d.begin()+off)&&std::memcmp(&r.expected,&out.result[i],sizeof(FuseResult))==0,"device residual mismatch");off+=r.c.size();++checked;}
  },&l);
  MixedQueueOptions options{};options.external_ledger=&ledger;
  auto st=execute_mixed_frontier(ledger.capacity(),std::span(&work,1),false,options);
  need(st.completed==1&&st.terminal==Credits{}&&provider->idle(),"residual terminal");
  service+=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-start).count();uploads+=l.c;downloads+=l.scratch-l.c;++waves;pending.clear();
 };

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
  pending.push_back({j,p,r,std::move(c),std::move(qe),std::move(de),std::move(scan),cost,ec,{h[3],h[28],h[27],h[4],h[29]}});
  if(pending.size()==cap)run();

 }
 run();need(checked==nmatch,"coverage");
 provider.reset();need(session->close(),"cleanup");auto stats=session->backing_stats();need(!stats.allocated_device&&!stats.allocated_pinned&&(!mock||live()==0),"terminal resources");
 std::cout<<"RESIDUAL_PROVIDER "<<(mock?"isolated_test":"physical")<<" cta="<<cta<<" jobs="<<checked<<" waves="<<waves<<" h2d="<<uploads<<" d2h="<<downloads<<" service_us="<<service<<" terminal=0"<<std::endl;
 need(nmatch>0,"empty join");printf("RESIDUAL_CHAIN_EXACT %u/%u coeffs=%llu nonzero=%u zero=%u\n",nmatch,nmatch,(unsigned long long)coeffs,nonzero,zero);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}

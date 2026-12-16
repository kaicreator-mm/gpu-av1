#include "typed_device_session.hpp"
#include <chrono>
#include <fstream>
#include <iostream>
#include <cstdlib>
#include <sys/file.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>
static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
using namespace r9svt;using namespace hetero;
template<class T>void get(std::ifstream&f,T*p,size_t n){coeff_need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
template<class F>void reject(F f){bool ok=false;try{f();}catch(const std::exception&){ok=true;}coeff_need(ok,"expected rejection");}
struct Record{FuseJob job{};QuantParams p{};std::vector<TranLow> c,q,d,qe,de;std::vector<int16_t>s;LvMapCoeffCost cost;LvMapEobCost ec;FuseResult expected{};};
Record read(std::ifstream&f,CoeffKind k){
 Record r;uint64_t id;get(f,&id,1);
 if(k==CoeffKind::rdoq){
  std::array<uint32_t,27>h;get(f,h.data(),27);unsigned n=h[2];coeff_need(h[0]==0x54583931&&h[1]==1&&n&&n<=1024&&h[24]==sizeof(r.cost)&&h[25]==sizeof(r.ec),"RDOQ header");
  r.job.txb={n,h[3],h[5],h[6],h[7],h[8],h[9],h[10],h[11],h[12],h[13],int32_t(h[14]),int32_t(h[15]),h[16],h[17],h[18],h[19],h[26]};
  r.c.resize(n);r.q.resize(n);r.d.resize(n);r.s.resize(n);r.qe.resize(n);r.de.resize(n);std::vector<uint8_t>iq(n);
  get(f,r.c.data(),n);get(f,r.q.data(),n);get(f,r.d.data(),n);get(f,r.s.data(),n);get(f,r.p.dequant,2);get(f,iq.data(),n);get(f,&r.cost,1);get(f,&r.ec,1);get(f,r.qe.data(),n);get(f,r.de.data(),n);r.expected.eob=h[4];
 }else{
  std::array<uint32_t,30>h;get(f,h.data(),30);unsigned n=h[2];coeff_need(h[0]==0x46553931&&h[1]==1&&n&&n<=1024&&h[25]==sizeof(r.cost)&&h[26]==sizeof(r.ec),"fused header");
  r.job={{n,0,h[5],h[6],h[7],h[8],h[9],h[10],h[11],h[12],h[13],int32_t(h[14]),int32_t(h[15]),h[16],h[17],h[18],0,h[19]},h[20],h[21],h[22],h[23],h[24]};
  r.c.resize(n);r.s.resize(n);r.qe.resize(n);r.de.resize(n);get(f,&r.p,1);get(f,r.c.data(),n);get(f,r.s.data(),n);get(f,&r.cost,1);get(f,&r.ec,1);get(f,r.qe.data(),n);get(f,r.de.data(),n);r.expected={h[3],h[28],h[27],h[4],h[29]};
 }return r;
}
static void held(const char*name,const char*path){
 const char*s=std::getenv(name);need(s&&*s,"missing physical lease");char*end=nullptr;long fd=std::strtol(s,&end,10);
 need(end&&!*end&&fd>=3&&fd<1024,"lease fd");struct stat a{},b{};
 need(fstat(int(fd),&a)==0&&stat(path,&b)==0&&S_ISREG(a.st_mode)&&a.st_dev==b.st_dev&&a.st_ino==b.st_ino,"lease identity");
 need(flock(int(fd),LOCK_EX|LOCK_NB)==0,"lease exclusive");
 int ck=open(path,O_RDONLY|O_CLOEXEC);need(ck>=0,"lease open");int rc=flock(ck,LOCK_EX|LOCK_NB),e=errno;close(ck);need(rc!=0&&(e==EWOULDBLOCK||e==EAGAIN),"lease not held");
}

int main(int argc,char**argv){try{
 // Offline preflight never constructs CudaDriver. Verify all captured records
 // fit the same conservative provider and worst-case lane as physical mode.
 if(argc==4&&std::string(argv[3])=="--preflight"){
  auto plan=plan_lane({LaneKind::coeff,255});
  coeff_need(plan.bytes<=16*1024*1024&&plan.bytes+plan.control+65536<=32*1024*1024,"preflight envelope");
  unsigned total=0;
  for(int k=1;k<=2;++k){
   std::ifstream f(argv[k],std::ios::binary);coeff_need(bool(f),"open");unsigned jobs=0;size_t n=0;
   while(f.peek()!=EOF){
    coeff_need(jobs<255,"panel capacity");auto r=read(f,CoeffKind::rdoq);
    check_coeff(CoeffKind::rdoq,{r.job,r.p,r.c,r.q,r.d,r.s,&r.cost,&r.ec});
    n+=r.c.size();++jobs;
   }
   coeff_need(jobs==255&&n==(k==1?13392u:67200u),"panel coverage");total+=jobs;
   std::cout<<"MATCHED_RDOQ_PREFLIGHT panel="<<(k==1?"bbb":"misty")<<" jobs="<<jobs<<" coeffs="<<n<<" lane_bytes="<<plan.bytes<<" control_bytes="<<plan.control<<"\n";
  }
  coeff_need(total==510,"coverage");return 0;
 }
 coeff_need(argc==5,"usage: bbb-txb misty-txb rdoq.ptx fused.ptx | bbb-txb misty-txb --preflight");
 held("R9_ME_SHARED_FD","/home/cc/.cache/v100-shared-lease/lease.lock");held("R9_ME_PROJECT_FD","/home/cc/build/gpu-av1-physical.lock");
 CudaDriver api;coeff_need(!dlsym(api.lib,"r9_fake_live"),"physical driver required");
 auto load=[](const char*path){std::ifstream f(path,std::ios::binary|std::ios::ate);coeff_need(bool(f),"PTX open");auto n=f.tellg();coeff_need(n>0&&n<16*1024*1024,"PTX size");std::vector<char>v(size_t(n)+1);f.seekg(0);coeff_need(bool(f.read(v.data(),n)),"PTX read");return v;};
 auto rd=load(argv[3]),fu=load(argv[4]);std::array<ModuleSpec,2>mods{{{rd,{"r9_rdoq_batch"}},{fu,{"r9_fused_coeff"}}}};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=16<<20;p.admitted[Resource::pinned_bytes]=16<<20;p.admitted[Resource::host_bytes]=32<<20;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=1;
 std::array<LaneRequest,1>req{{{LaneKind::coeff,255}}};
 auto session=TypedDeviceSession::open(api,42,p,req,{},65536,0,mods);auto provider=session->coeff(0);
 unsigned total=0;uint64_t seq=0;
 auto us=[](auto t){return std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-t).count();};
 auto median=[](std::vector<double>&v){std::sort(v.begin(),v.end());return (v[31]+v[32])/2;};
 for(int k=1;k<=2;++k){
  std::ifstream f(argv[k],std::ios::binary);coeff_need(bool(f),"open");std::vector<Record>records;
  while(f.peek()!=EOF){coeff_need(records.size()<255,"panel capacity");records.push_back(read(f,CoeffKind::rdoq));}
  coeff_need(records.size()==255,"panel coverage");
  std::vector<CoeffInput> in;size_t n=0;for(auto&r:records){in.push_back({r.job,r.p,r.c,r.q,r.d,r.s,&r.cost,&r.ec});n+=r.c.size();}
  coeff_need(n==(k==1?13392u:67200u),"coefficient coverage");
  std::vector<TranLow> q(n),dq(n);std::vector<uint16_t>eob(records.size());std::vector<double>pack,wave,all;
  CoeffPackStats packed{};
  for(unsigned rep=0;rep<=64;++rep){
   auto start=std::chrono::steady_clock::now();
   auto w=provider->prepare(++seq,CoeffKind::rdoq,in,[&](CoeffOutput out){
    coeff_need(out.q.size()==n&&out.dq.size()==n&&out.eobs.size()==records.size(),"output extent");
    std::copy(out.q.begin(),out.q.end(),q.begin());std::copy(out.dq.begin(),out.dq.end(),dq.begin());std::copy(out.eobs.begin(),out.eobs.end(),eob.begin());
   },&packed);
   double prep=us(start);auto t=std::chrono::steady_clock::now();
   auto s=execute_mixed_frontier(p.admitted,std::span(&w,1),false);double elapsed=us(t),sum=us(start);
   coeff_need(s.completed==1&&s.terminal==Credits{}&&provider->idle(),"terminal");
   size_t off=0;for(size_t i=0;i<records.size();++i){auto&r=records[i];coeff_need(std::equal(r.qe.begin(),r.qe.end(),q.begin()+off)&&std::equal(r.de.begin(),r.de.end(),dq.begin()+off)&&eob[i]==r.expected.eob,"native output");off+=r.c.size();++total;}
   if(rep){pack.push_back(prep);wave.push_back(elapsed);all.push_back(sum);}
  }
  auto pm=median(pack),wm=median(wave),am=median(all);
  std::cout<<"MATCHED_RDOQ panel="<<(k==1?"bbb":"misty")<<" jobs="<<records.size()<<" coeffs="<<n<<" reps=64 pack_median_us="<<pm<<" wave_median_us="<<wm<<" total_median_us="<<am<<" total_p95_us="<<all[60]<<" h2d_bytes="<<packed.layout.out<<" d2h_bytes="<<packed.layout.end-packed.layout.q<<" rate_tables="<<packed.rates<<" eob_tables="<<packed.ecs<<" quant_tables="<<packed.quants<<"\n";
 }
 coeff_need(total==510*65,"coverage");provider.reset();coeff_need(session->close(),"cleanup");auto s=session->backing_stats();coeff_need(!s.allocated_device&&!s.allocated_pinned,"backing residual");
 std::cout<<"MATCHED_RDOQ_EXACT checked="<<total<<" distinct=510 terminal=0\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

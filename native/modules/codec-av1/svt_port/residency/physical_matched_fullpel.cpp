// Matched A02 Fullpel groups: same 63/35/28 windows as benchmark_native_fullpel.
// Physical mode requires inherited machine leases; isolated mode is never timing evidence.
#include "resident_ready_me.hpp"
#include <chrono>
#include <fstream>
#include <iostream>
#include <cstdlib>
#include <sys/file.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>
using namespace r9svt;using namespace hetero;
static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
static void held(const char*name,const char*path){
 const char*s=std::getenv(name);need(s&&*s,"missing physical lease");char*end=nullptr;long fd=std::strtol(s,&end,10);
 need(end&&!*end&&fd>=3&&fd<1024,"lease fd");struct stat a{},b{};
 need(fstat(int(fd),&a)==0&&stat(path,&b)==0&&S_ISREG(a.st_mode)&&a.st_dev==b.st_dev&&a.st_ino==b.st_ino,"lease identity");
 need(flock(int(fd),LOCK_EX|LOCK_NB)==0,"lease exclusive");
 int ck=open(path,O_RDONLY|O_CLOEXEC);need(ck>=0,"lease open");int rc=flock(ck,LOCK_EX|LOCK_NB),e=errno;close(ck);need(rc!=0&&(e==EWOULDBLOCK||e==EAGAIN),"lease not held");
}

struct Group{
 std::shared_ptr<std::vector<uint8_t>>src=std::make_shared<std::vector<uint8_t>>(),ref=std::make_shared<std::vector<uint8_t>>();
 std::vector<r9full::Search> jobs;std::vector<r9full::Best> initial,expected;
};
int main(int argc,char**argv){try{
 need(argc==4,"usage: bbb-fullpel misty-fullpel Fullpel.ptx | --preflight");
 bool pre=std::string(argv[3])=="--preflight";
 if(!pre){held("R9_ME_SHARED_FD","/home/cc/.cache/v100-shared-lease/lease.lock");held("R9_ME_PROJECT_FD","/home/cc/build/gpu-av1-physical.lock");}
 std::array<Group,4>groups;constexpr unsigned bytes=12*1024*1024;
 for(int k=1;k<=2;++k){std::ifstream f(argv[k],std::ios::binary);need(bool(f),"capture open");
  while(f.peek()!=EOF){uint64_t id;std::array<uint32_t,9>h;std::array<uint32_t,85>s0,m0,s1,m1;get(f,&id,1);get(f,h.data(),9);
   need(h[0]==0x46503931&&h[1]==1&&h[2]&&h[2]<=128&&h[3]&&h[3]<=128&&h[6]<=1&&h[7]==h[2]+63&&h[8]==h[3]+63,"header");
   auto&g=groups[2*(k-1)+h[6]];need(g.jobs.size()<126,"group capacity");
   get(f,s0.data(),85);get(f,m0.data(),85);get(f,s1.data(),85);get(f,m1.data(),85);
   size_t so=g.src->size(),ro=g.ref->size(),rn=size_t(h[7])*h[8]+8;
   need(so+4104+64<=bytes&&ro+rn+64<=bytes,"arena capacity");
   r9full::Search q{0,0,64,h[7],h[2],h[3],h[6],int32_t(h[4]),int32_t(h[5])};need(r9full::valid(q,4104,rn),"geometry");
   g.src->resize((so+4104+67)&~size_t(3));g.ref->resize((ro+rn+67)&~size_t(3));get(f,g.src->data()+so,4104);get(f,g.ref->data()+ro,rn);
   q.so=so;q.ro=ro;g.jobs.push_back(q);
   for(unsigned i=0;i<85;++i){g.initial.push_back({s0[i],m0[i]});g.expected.push_back({s1[i],m1[i]});}
  }
 }
 need(groups[0].jobs.empty()&&groups[1].jobs.size()==63&&groups[2].jobs.size()==35&&groups[3].jobs.size()==28,"capture coverage");
 if(pre){for(unsigned i=0;i<4;++i){auto&g=groups[i];if(!g.jobs.empty())std::cout<<"MATCHED_FULLPEL_PREFLIGHT panel="<<(i<2?"bbb":"misty")<<" shape="<<(i%2?"sub":"full")<<" jobs="<<g.jobs.size()<<" arena_bytes="<<g.src->size()+g.ref->size()<<"\n";}return 0;}
 CudaDriver d;need(!dlsym(d.lib,"r9_fake_live"),"physical driver required");
 std::ifstream f(argv[3],std::ios::binary|std::ios::ate);need(bool(f),"PTX open");auto len=f.tellg();need(len>0&&len<16*1024*1024,"PTX size");std::vector<char>image(size_t(len)+1);f.seekg(0);need(bool(f.read(image.data(),len)),"PTX read");
 std::array<LaneRequest,2>req{{{LaneKind::upload,bytes},{LaneKind::fullpel,126}}};std::array<uint64_t,2>frames{bytes,bytes};
 std::array<ModuleSpec,1>mods{{{image,{"r9_fullpel"}}}};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=32<<20;p.admitted[Resource::pinned_bytes]=16<<20;p.admitted[Resource::host_bytes]=18<<20;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;
 auto session=TypedDeviceSession::open(d,42,p,req,frames,65536,0,mods);auto u=session->upload(0);auto full=session->fullpel(1);CreditLedger ledger(p.admitted);Credits charge{};charge[Resource::task_slots]=charge[Resource::event_slots]=1;
 Id seq=100,epoch=0;unsigned checked=0;
 auto upload=[&](size_t slot,Id v,const auto&a){auto op=ledger.operation(++seq);u->prepare(slot,v,*a,a,op);auto t=ledger.admit(charge,op);need(bool(t),"upload admit");auto ev=u->submit(op);auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);while(ev->poll()==EventStatus::pending){need(std::chrono::steady_clock::now()<end,"upload timeout");std::this_thread::yield();}auto proof=ev->proof();need(bool(proof),"upload proof");u->publish(*proof);ledger.complete(*t,*proof);};
 auto us=[](auto t){return std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-t).count();};
 for(unsigned i=0;i<groups.size();++i){auto&g=groups[i];if(g.jobs.empty())continue;
  std::vector<double>resident,cold,up;std::vector<r9full::Best>out(g.expected.size());
  auto wave=[&]{std::array<ReadyMeBatch,1>w{{ReadyFullpelBatch{++seq,{0,epoch},{1,epoch},full,g.jobs,g.initial,[&](auto a){need(a.size()==out.size(),"result extent");std::copy(a.begin(),a.end(),out.begin());}}}};auto st=run_ready_me(u,ledger,w);need(st.completed==1&&st.terminal==Credits{},"wave terminal");};
  auto verify=[&]{for(size_t j=0;j<out.size();++j){auto a=out[j],b=g.expected[j];need(a.sad==b.sad&&a.mv==b.mv,"native result");++checked;}};
  auto begin=[&]{++epoch;upload(0,epoch,g.src);upload(1,epoch,g.ref);};
  auto end=[&]{for(unsigned j=0;j<2;++j){u->seal(j,epoch);u->commit(j,epoch);u->retire(j,epoch);}};
  begin();for(unsigned rep=0;rep<=64;++rep){auto t=std::chrono::steady_clock::now();wave();auto elapsed=us(t);verify();if(rep)resident.push_back(elapsed);}end();
  for(unsigned rep=0;rep<=64;++rep){auto t=std::chrono::steady_clock::now();begin();auto a=us(t);wave();auto b=us(t);verify();end();if(rep){up.push_back(a);cold.push_back(b);}}
  auto med=[](auto&v){std::sort(v.begin(),v.end());return (v[31]+v[32])/2;};
  std::cout<<"MATCHED_FULLPEL panel="<<(i<2?"bbb":"misty")<<" shape="<<(i%2?"sub":"full")<<" jobs="<<g.jobs.size()<<" reps=64 arena_bytes="<<g.src->size()+g.ref->size()<<" resident_median_us="<<med(resident)<<" upload_median_us="<<med(up)<<" cold_median_us="<<med(cold)<<" resident_p95_us="<<resident[60]<<" cold_p95_us="<<cold[60]<<"\n";
 }
 need(checked==126*85*130&&ledger.used()==Credits{}&&u->idle(),"coverage");full.reset();u.reset();need(session->close(),"cleanup");auto st=session->backing_stats();need(!st.allocated_device&&!st.allocated_pinned,"terminal backing");
 std::cout<<"MATCHED_FULLPEL_EXACT partition_checks="<<checked<<" distinct=126 terminal=0\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

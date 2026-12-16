// Matched A02 HME groups: same 39/8/255 searches as benchmark_native_hme.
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
struct Group{std::shared_ptr<std::vector<uint8_t>>src=std::make_shared<std::vector<uint8_t>>(),ref=std::make_shared<std::vector<uint8_t>>();std::vector<r9me::Search> jobs;std::vector<r9me::Result> expected;};
int main(int argc,char**argv){try{
 need(argc==4||argc==5,"usage: bbb-me misty-me ME.ptx [isolated-test]");
 bool mock=argc==5;need(!mock||std::string(argv[4])=="isolated-test","mode");
 if(!mock){held("R9_ME_SHARED_FD","/home/cc/.cache/v100-shared-lease/lease.lock");held("R9_ME_PROJECT_FD","/home/cc/build/gpu-av1-physical.lock");}
 CudaDriver d;auto live=reinterpret_cast<int(*)()>(dlsym(d.lib,"r9_fake_live"));auto transfer=reinterpret_cast<void(*)(int)>(dlsym(d.lib,"r9_fake_transfer"));need(bool(live)==mock&&bool(transfer)==mock,"driver separation");if(mock)transfer(1);
 std::ifstream f(argv[3],std::ios::binary|std::ios::ate);need(bool(f),"PTX open");auto len=f.tellg();need(len>0&&len<16*1024*1024,"PTX size");std::vector<char>image(size_t(len)+1);f.seekg(0);need(bool(f.read(image.data(),len)),"PTX read");
 std::array<Group,4>groups;
 for(int k=1;k<=2;++k){std::ifstream in(argv[k],std::ios::binary);need(bool(in),"capture open");
  while(in.peek()!=EOF){uint64_t id,sad;std::array<uint32_t,17>h;get(in,&id,1);get(in,h.data(),17);get(in,&sad,1);need(h[0]==0x4d453931&&h[1]==1&&h[11]<=4194304&&h[12]<=4194304,"header");
   auto&g=groups[2*(k-1)+(uint64_t(h[8])*h[9]>64)];size_t so=g.src->size(),ro=g.ref->size();
   // Align each captured arena, retain guard bytes; no full-frame padding upload.
   need(so+h[11]+64<=12*1024*1024&&ro+h[12]+64<=12*1024*1024,"capture capacity");
   r9me::Search q{0,0,h[3],h[4],h[5],h[6],h[7],h[8],h[9],h[10],int32_t(h[13]),int32_t(h[14])};need(r9me::valid(q,h[11],h[12]),"geometry");
   g.src->resize((so+h[11]+67)&~size_t(3));g.ref->resize((ro+h[12]+67)&~size_t(3));get(in,g.src->data()+so,h[11]);get(in,g.ref->data()+ro,h[12]);q.so=so;q.ro=ro;g.jobs.push_back(q);g.expected.push_back({uint32_t(sad),int32_t(h[15]),int32_t(h[16])});
  }
 }
 need(groups[0].jobs.size()==39&&groups[1].jobs.size()==8&&groups[2].jobs.empty()&&groups[3].jobs.size()==255,"capture coverage");
 constexpr unsigned bytes=12*1024*1024;
 std::array<LaneRequest,2>req{{{LaneKind::upload,bytes},{LaneKind::hme,256}}};std::array<uint64_t,2>frames{bytes,bytes};
 std::array<ModuleSpec,1>mods{{{image,{"r9_me_small","r9_me_large"}}}};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=32<<20;p.admitted[Resource::pinned_bytes]=16<<20;p.admitted[Resource::host_bytes]=18<<20;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;
 auto session=TypedDeviceSession::open(d,42,p,req,frames,65536,0,mods);auto u=session->upload(0);auto hme=session->hme(1);CreditLedger ledger(p.admitted);Credits charge{};charge[Resource::task_slots]=charge[Resource::event_slots]=1;
 Id seq=100,epoch=0;unsigned checked=0;
 auto upload=[&](size_t slot,Id v,const auto&a){auto op=ledger.operation(++seq);u->prepare(slot,v,*a,a,op);auto t=ledger.admit(charge,op);need(bool(t),"upload admit");auto ev=u->submit(op);auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);while(ev->poll()==EventStatus::pending){need(std::chrono::steady_clock::now()<end,"upload timeout");std::this_thread::yield();}auto proof=ev->proof();need(bool(proof),"upload proof");u->publish(*proof);ledger.complete(*t,*proof);};
 auto us=[](auto t){return std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-t).count();};
 for(unsigned i=0;i<groups.size();++i){auto&g=groups[i];if(g.jobs.empty())continue;
  std::vector<double>resident,cold,up;std::vector<r9me::Result>out(g.jobs.size());
  auto wave=[&]{std::array<ReadyMeBatch,1>w{{ReadyHmeBatch{++seq,{0,epoch},{1,epoch},i%2?HmeRoute::large_gpu:HmeRoute::small_gpu,hme,g.jobs,[&](auto a){need(a.size()==out.size(),"result extent");std::copy(a.begin(),a.end(),out.begin());}}}};auto st=run_ready_me(u,ledger,w);need(st.completed==1&&st.terminal==Credits{},"wave terminal");};
  auto verify=[&]{for(size_t j=0;j<out.size();++j){auto a=out[j],b=g.expected[j];need(a.sad==b.sad&&a.x==b.x&&a.y==b.y,"native result");++checked;}};
  auto begin=[&]{++epoch;upload(0,epoch,g.src);upload(1,epoch,g.ref);};
  auto end=[&]{for(unsigned j=0;j<2;++j){u->seal(j,epoch);u->commit(j,epoch);u->retire(j,epoch);}};
  begin();for(unsigned rep=0;rep<=64;++rep){auto t=std::chrono::steady_clock::now();wave();auto elapsed=us(t);verify();if(rep)resident.push_back(elapsed);}end();
  for(unsigned rep=0;rep<=64;++rep){auto t=std::chrono::steady_clock::now();begin();auto a=us(t);wave();auto b=us(t);verify();end();if(rep){up.push_back(a);cold.push_back(b);}}
  auto med=[](auto&v){std::sort(v.begin(),v.end());return (v[31]+v[32])/2;};
  std::cout<<"MATCHED_HME mode="<<(mock?"isolated_test":"physical")<<" panel="<<(i<2?"bbb":"misty")<<" shape="<<(i%2?"large":"small")<<" jobs="<<g.jobs.size()<<" reps=64 arena_bytes="<<g.src->size()+g.ref->size()<<" descriptor_bytes="<<g.jobs.size()*sizeof(r9me::Search)<<" result_bytes="<<g.jobs.size()*sizeof(r9me::Result);
  if(!mock)std::cout<<" resident_median_us="<<med(resident)<<" upload_median_us="<<med(up)<<" cold_median_us="<<med(cold)<<" resident_p95_us="<<resident[60]<<" cold_p95_us="<<cold[60];
  std::cout<<'\n';
 }
 need(checked==302*130&&ledger.used()==Credits{}&&u->idle(),"coverage");hme.reset();u.reset();need(session->close(),"cleanup");auto st=session->backing_stats();need(!st.allocated_device&&!st.allocated_pinned&&(!mock||live()==0),"terminal backing");
 std::cout<<"MATCHED_HME_EXACT checked="<<checked<<" distinct=302 terminal=0\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

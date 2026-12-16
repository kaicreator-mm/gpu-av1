#include "resident_ready_me.hpp"
#include <fstream>
#include <chrono>
#include <cstdlib>
#include <sys/file.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>
#include <iostream>
using namespace r9svt;using namespace hetero;
static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
// The owner uses the same inherited lease identity checks as the native bridge.
static void lease(const char*name,const char*path){
 const char*s=std::getenv(name);need(s&&*s,"missing lease");char*end=nullptr;long fd=std::strtol(s,&end,10);
 need(end&&!*end&&fd>=3&&fd<1024,"lease fd");struct stat a{},b{};
 need(fstat(int(fd),&a)==0&&stat(path,&b)==0&&S_ISREG(a.st_mode)&&a.st_dev==b.st_dev&&a.st_ino==b.st_ino,"lease identity");
 need(flock(int(fd),LOCK_EX|LOCK_NB)==0,"lease exclusive");int check=open(path,O_RDONLY|O_CLOEXEC);need(check>=0,"lease open");
 int rc=flock(check,LOCK_EX|LOCK_NB),e=errno;close(check);need(rc!=0&&(e==EWOULDBLOCK||e==EAGAIN),"lease not held");
}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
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

int main(int argc,char**argv){try{
 need(argc==12,"HME HME Fullpel Fullpel RDOQ RDOQ ME.ptx Fullpel.ptx RDOQ.ptx Fused.ptx serial|mixed");
 std::string mode=argv[11];need(mode=="serial"||mode=="mixed","mode");bool serialized=mode=="serial",joint=true;
 lease("R9_ME_SHARED_FD","/home/cc/.cache/v100-shared-lease/lease.lock");
 lease("R9_ME_PROJECT_FD","/home/cc/build/gpu-av1-physical.lock");
 CudaDriver d;need(!dlsym(d.lib,"r9_fake_live")&&!dlsym(d.lib,"r9_fake_transfer"),"physical driver required");
 auto load=[](const char*path){std::ifstream f(path,std::ios::binary|std::ios::ate);need(bool(f),"PTX open");auto n=f.tellg();need(n>0&&n<16*1024*1024,"PTX extent");std::vector<char>v(size_t(n)+1);f.seekg(0);need(bool(f.read(v.data(),n)),"PTX read");return v;};
 auto me=load(argv[7]),fp_image=load(argv[8]),rd_image=load(argv[9]),fu_image=load(argv[10]);
 constexpr size_t bytes=12*1024*1024;
 std::vector<LaneRequest> req{{LaneKind::upload,bytes},{LaneKind::hme,32},{LaneKind::hme,32},{LaneKind::fullpel,16}};if(joint)req.push_back({LaneKind::coeff,32});std::array<uint64_t,2>frames{bytes,bytes};
 std::vector<ModuleSpec>mods{{me,{"r9_me_small","r9_me_large"}},{fp_image,{"r9_fullpel"}},{rd_image,{"r9_rdoq_batch"}},{fu_image,{"r9_fused_coeff"}}};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=32*1024*1024;p.admitted[Resource::pinned_bytes]=16*1024*1024;p.admitted[Resource::host_bytes]=18*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=joint?5:4;
 auto s=TypedDeviceSession::open(d,42,p,req,frames,65536,0,mods);auto u=s->upload(0);auto small=s->hme(1);auto large=s->hme(2);auto full=s->fullpel(3);std::shared_ptr<CoeffProvider<>> coeff;if(joint)coeff=s->coeff(4);
 CreditLedger ledger(p.admitted);Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;
 auto src=std::make_shared<std::vector<uint8_t>>(bytes),ref=std::make_shared<std::vector<uint8_t>>(bytes);
 Id seq=100;unsigned hc=0,fc=0,waves=0,uploads=0;uint64_t peak=0,joint_peak=0;unsigned rc=0,joint_waves=0;uint64_t wave_ns=0;
 auto upload=[&](size_t i,Id epoch,const auto&a){auto op=ledger.operation(++seq);u->prepare(i,epoch,*a,a,op);auto t=ledger.admit(c,op);need(bool(t),"upload admit");auto ev=u->submit(op);auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);while(ev->poll()==EventStatus::pending){need(std::chrono::steady_clock::now()<deadline,"upload timeout");std::this_thread::yield();}auto proof=ev->proof();need(bool(proof),"upload proof");u->publish(*proof);ledger.complete(*t,*proof);++uploads;};
 for(int k=1;k<=2;++k){
  size_t so=0,ro=0;std::array<std::vector<r9me::Search>,2>hj;std::array<std::vector<r9me::Result>,2>he;
  std::vector<r9full::Search> fj;std::vector<r9full::Best> fp,fe;
  std::ifstream f(argv[k],std::ios::binary);need(bool(f),"HME open");
  while(f.peek()!=EOF){uint64_t id,sad;std::array<uint32_t,17>h;get(f,&id,1);get(f,h.data(),17);get(f,&sad,1);
   need(h[0]==0x4d453931&&h[1]==1&&h[11]<=bytes-so&&h[12]<=bytes-ro,"HME header");get(f,src->data()+so,h[11]);get(f,ref->data()+ro,h[12]);
   unsigned g=uint64_t(h[8])*h[9]>64;hj[g].push_back({uint32_t(so),uint32_t(ro),h[3],h[4],h[5],h[6],h[7],h[8],h[9],h[10],int32_t(h[13]),int32_t(h[14])});he[g].push_back({uint32_t(sad),int32_t(h[15]),int32_t(h[16])});so+=h[11];ro+=h[12];
  }
  std::ifstream g(argv[k+2],std::ios::binary);need(bool(g),"Fullpel open");
  while(g.peek()!=EOF){uint64_t id;std::array<uint32_t,9>h;std::array<uint32_t,85>s0,m0,s1,m1;get(g,&id,1);get(g,h.data(),9);
   need(h[0]==0x46503931&&h[1]==1&&h[2]&&h[2]<=128&&h[3]&&h[3]<=128&&h[7]==h[2]+63&&h[8]==h[3]+63,"Fullpel header");
   get(g,s0.data(),85);get(g,m0.data(),85);get(g,s1.data(),85);get(g,m1.data(),85);
   size_t rn=h[7]*h[8]+8;need(4104<=bytes-so&&rn<=bytes-ro,"arena capacity");
   get(g,src->data()+so,4104);get(g,ref->data()+ro,rn);
   fj.push_back({uint32_t(so),uint32_t(ro),64,h[7],h[2],h[3],h[6],int32_t(h[4]),int32_t(h[5])});so+=4104;ro+=rn;
   for(unsigned i=0;i<85;i++){fp.push_back({s0[i],m0[i]});fe.push_back({s1[i],m1[i]});}
  }
  upload(0,k,src);upload(1,k,ref);
  size_t pos[2]={},q=0;std::ifstream rd;if(joint){rd.open(argv[k+4],std::ios::binary);need(bool(rd),"RDOQ open");}
  while(pos[0]<hj[0].size()||pos[1]<hj[1].size()||q<fj.size()||(joint&&rd.peek()!=EOF)){
   std::vector<ReadyMeBatch> wave;
   for(unsigned i=0;i<2;i++){size_t n=std::min<size_t>(32,hj[i].size()-pos[i]);if(!n)continue;size_t begin=pos[i];
    wave.emplace_back(ReadyHmeBatch{++seq,{0,Id(k)},{1,Id(k)},i?HmeRoute::large_gpu:HmeRoute::small_gpu,i?large:small,{hj[i].begin()+begin,hj[i].begin()+begin+n},
     [&,i,begin,n](auto a){need(a.size()==n,"HME result size");for(size_t j=0;j<n;j++){auto x=a[j],e=he[i][begin+j];need(x.sad==e.sad&&x.x==e.x&&x.y==e.y,"HME native");++hc;}}});pos[i]+=n;
   }
   size_t n=std::min<size_t>(16,fj.size()-q);
   if(n){size_t begin=q;wave.emplace_back(ReadyFullpelBatch{++seq,{0,Id(k)},{1,Id(k)},full,{fj.begin()+q,fj.begin()+q+n},{fp.begin()+85*q,fp.begin()+85*(q+n)},
    [&,begin,n](auto a){need(a.size()==n*85,"Fullpel result size");for(size_t j=0;j<a.size();j++){auto x=a[j],e=fe[85*begin+j];need(x.sad==e.sad&&x.mv==e.mv,"Fullpel native");}fc+=n;}});q+=n;}
   std::vector<Record> records;std::optional<MixedWork> work;
   if(joint){
    while(records.size()<32&&rd.peek()!=EOF)records.push_back(read(rd,CoeffKind::rdoq));
    if(!records.empty()){
     std::vector<CoeffInput> input;for(auto&r:records)input.push_back({r.job,r.p,r.c,r.q,r.d,r.s,&r.cost,&r.ec});
     work.emplace(coeff->prepare(++seq,CoeffKind::rdoq,input,[&](CoeffOutput out){
      size_t off=0;for(size_t i=0;i<records.size();++i){auto&r=records[i];need(std::equal(r.qe.begin(),r.qe.end(),out.q.begin()+off)&&std::equal(r.de.begin(),r.de.end(),out.dq.begin()+off)&&out.eobs[i]==r.expected.eob,"RDOQ native");off+=r.c.size();++rc;}
     }));
    }
   }
   auto extra=work?std::span<const MixedWork>(&*work,1):std::span<const MixedWork>{};
   auto start=std::chrono::steady_clock::now();auto st=run_ready_me(u,ledger,wave,serialized,extra);wave_ns+=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();need(st.completed==wave.size()+extra.size()&&st.terminal==Credits{},"wave terminal");peak=std::max(peak,st.peak_active);++waves;
   if(!wave.empty()&&work){++joint_waves;joint_peak=std::max(joint_peak,st.peak_active);}

  }
  for(unsigned i=0;i<2;i++){u->seal(i,k);u->commit(i,k);u->retire(i,k);}
 }
 need(rc==510&&joint_waves>0&&hc==302&&fc==126&&ledger.used()==Credits{}&&u->idle(),"coverage");
 need(serialized?peak==1:joint_peak>=2,"frontier peak");
 coeff.reset();small.reset();large.reset();full.reset();u.reset();
 need(s->close(),"physical cleanup");auto stats=s->backing_stats();need(!stats.allocated_device&&!stats.allocated_pinned,"terminal");
 std::cout<<"PHYSICAL_MIXED_ME_RD_PASS mode="<<mode<<" HME="<<hc<<" FULLPEL="<<fc<<" partitions="<<fc*85<<" RDOQ="<<rc<<" waves="<<waves<<" peak_active="<<peak<<" uploads="<<uploads<<" joint_waves="<<joint_waves<<" joint_peak="<<joint_peak<<" wave_ns="<<wave_ns<<" terminal_bytes="<<stats.allocated_device+stats.allocated_pinned<<"\n";
 return 0;}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

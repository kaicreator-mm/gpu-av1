#include <chrono>
#include "resident_ready_me.hpp"
#include <fstream>
#include <iostream>
using namespace r9svt;using namespace hetero;
static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
template<class F>void reject(F f){bool yes=false;try{f();}catch(const std::exception&){yes=true;}need(yes,"expected rejection");}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
int main(int argc,char**argv){try{
 need(argc==7,"HME HME Fullpel Fullpel ME.ptx Fullpel.ptx");
 CudaDriver d;need(!dlsym(d.lib,"r9_fake_live"),"physical driver required");
 auto load=[](const char*path){std::ifstream f(path,std::ios::binary|std::ios::ate);need(bool(f),"PTX open");auto n=f.tellg();need(n>0&&n<16*1024*1024,"PTX size");std::vector<char> v(size_t(n)+1);f.seekg(0);need(bool(f.read(v.data(),n)),"PTX read");return v;};
 auto me=load(argv[5]),fp_image=load(argv[6]);
 constexpr size_t bytes=12*1024*1024;
 std::array<LaneRequest,4> req{{{LaneKind::upload,bytes},{LaneKind::hme,32},{LaneKind::hme,32},{LaneKind::fullpel,16}}};std::array<uint64_t,2>frames{bytes,bytes};
 std::array<ModuleSpec,2>mods{{{me,{"r9_me_small","r9_me_large"}},{fp_image,{"r9_fullpel"}}}};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=32*1024*1024;p.admitted[Resource::pinned_bytes]=16*1024*1024;p.admitted[Resource::host_bytes]=18*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=4;
 auto s=TypedDeviceSession::open(d,42,p,req,frames,65536,0,mods);auto u=s->upload(0);auto small=s->hme(1);auto large=s->hme(2);auto full=s->fullpel(3);
 CreditLedger ledger(p.admitted);Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;
 auto src=std::make_shared<std::vector<uint8_t>>(bytes),ref=std::make_shared<std::vector<uint8_t>>(bytes);
 Id seq=100;unsigned hc=0,fc=0,waves=0,uploads=0;uint64_t peak=0,upload_us=0,wave_us=0;
 auto upload=[&](size_t i,Id epoch,const auto&a){auto start=std::chrono::steady_clock::now();auto op=ledger.operation(++seq);u->prepare(i,epoch,*a,a,op);auto t=ledger.admit(c,op);need(bool(t),"upload admit");auto ev=u->submit(op);while(ev->poll()==EventStatus::pending){need(std::chrono::steady_clock::now()-start<std::chrono::seconds(5),"upload timeout");std::this_thread::yield();}auto proof=ev->proof();need(bool(proof),"upload proof");u->publish(*proof);ledger.complete(*t,*proof);++uploads;upload_us+=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-start).count();};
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
  size_t pos[2]={},q=0;
  while(pos[0]<hj[0].size()||pos[1]<hj[1].size()||q<fj.size()){
   std::vector<ReadyMeBatch> wave;
   for(unsigned i=0;i<2;i++){size_t n=std::min<size_t>(32,hj[i].size()-pos[i]);if(!n)continue;size_t begin=pos[i];
    wave.emplace_back(ReadyHmeBatch{++seq,{0,Id(k)},{1,Id(k)},i?HmeRoute::large_gpu:HmeRoute::small_gpu,i?large:small,{hj[i].begin()+begin,hj[i].begin()+begin+n},
     [&,i,begin,n](auto a){need(a.size()==n,"HME result size");for(size_t j=0;j<n;j++){auto x=a[j],e=he[i][begin+j];need(x.sad==e.sad&&x.x==e.x&&x.y==e.y,"HME native");++hc;}}});pos[i]+=n;
   }
   size_t n=std::min<size_t>(16,fj.size()-q);
   if(n){size_t begin=q;wave.emplace_back(ReadyFullpelBatch{++seq,{0,Id(k)},{1,Id(k)},full,{fj.begin()+q,fj.begin()+q+n},{fp.begin()+85*q,fp.begin()+85*(q+n)},
    [&,begin,n](auto a){need(a.size()==n*85,"Fullpel result size");for(size_t j=0;j<a.size();j++){auto x=a[j],e=fe[85*begin+j];need(x.sad==e.sad&&x.mv==e.mv,"Fullpel native");}fc+=n;}});q+=n;}
   auto start=std::chrono::steady_clock::now();auto st=run_ready_me(u,ledger,wave);wave_us+=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-start).count();need(st.completed==wave.size()&&st.terminal==Credits{},"wave terminal");peak=std::max(peak,st.peak_active);++waves;
  }
  for(unsigned i=0;i<2;i++){u->seal(i,k);u->commit(i,k);u->retire(i,k);}
 }
 need(hc==302&&fc==126&&ledger.used()==Credits{}&&u->idle(),"coverage");
 small.reset();large.reset();full.reset();u.reset();
 need(s->close(),"physical cleanup");auto stats=s->backing_stats();need(!stats.allocated_device&&!stats.allocated_pinned,"backing residual");
 std::cout<<"PHYSICAL_RESIDENT_ME_PASS HME="<<hc<<" FULLPEL="<<fc<<" partitions="<<fc*85<<" waves="<<waves<<" peak_active="<<peak<<" uploads="<<uploads<<" upload_us="<<upload_us<<" wave_us="<<wave_us<<" terminal_bytes="<<stats.allocated_device+stats.allocated_pinned<<std::endl;
 return 0;}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

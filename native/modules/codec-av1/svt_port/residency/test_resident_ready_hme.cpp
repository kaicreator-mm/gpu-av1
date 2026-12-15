#include "resident_ready_hme.hpp"
#include <fstream>
#include <iostream>
using namespace r9svt;using namespace hetero;
static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
template<class F>void reject(F f){bool yes=false;try{f();}catch(const std::exception&){yes=true;}need(yes,"expected rejection");}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
int main(int argc,char**argv){try{
 need(argc==3,"input");CudaDriver d;
 auto live=reinterpret_cast<int(*)()>(dlsym(d.lib,"r9_fake_live"));auto transfer=reinterpret_cast<void(*)(int)>(dlsym(d.lib,"r9_fake_transfer"));auto failure=reinterpret_cast<void(*)(int)>(dlsym(d.lib,"r9_fake_launch_failure"));
 need(live&&transfer&&failure,"test DSO");transfer(1);
 constexpr size_t bytes=8*1024*1024;std::array<LaneRequest,3>req{{{LaneKind::upload,bytes},{LaneKind::hme,32},{LaneKind::hme,32}}};std::array<uint64_t,2>frames{bytes,bytes};
 const char image[]="test PTX";std::array<ModuleSpec,1>mods{{{{image,sizeof(image)},{"r9_me_small","r9_me_large"}}}};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=24*1024*1024;p.admitted[Resource::pinned_bytes]=10*1024*1024;p.admitted[Resource::host_bytes]=12*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=3;
 auto s=TypedDeviceSession::open(d,42,p,req,frames,65536,0,mods);auto u=s->upload(0);auto small=s->hme(1);auto large=s->hme(2);
 CreditLedger ledger(p.admitted);Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;
 auto src=std::make_shared<std::vector<uint8_t>>(bytes),ref=std::make_shared<std::vector<uint8_t>>(bytes);
 hetero::Id seq=100;unsigned total=0,waves=0,uploads=0;uint64_t peak=0;
 auto upload=[&](size_t i,Id epoch,const std::shared_ptr<std::vector<uint8_t>>&a){auto op=ledger.operation(++seq);u->prepare(i,epoch,*a,a,op);auto t=ledger.admit(c,op);need(bool(t),"upload admit");auto ev=u->submit(op);while(ev->poll()==EventStatus::pending){}auto proof=ev->proof();need(bool(proof),"upload proof");u->publish(*proof);ledger.complete(*t,*proof);++uploads;};
 for(int k=1;k<argc;k++){
  size_t so=0,ro=0;std::array<std::vector<r9me::Search>,2>jobs;std::array<std::vector<r9me::Result>,2>expected;
  std::ifstream f(argv[k],std::ios::binary);need(bool(f),"open");
  while(f.peek()!=EOF){uint64_t id,sad;std::array<uint32_t,17>h;get(f,&id,1);get(f,h.data(),17);get(f,&sad,1);
   need(h[0]==0x4d453931&&h[1]==1&&h[11]<=bytes-so&&h[12]<=bytes-ro,"header");get(f,src->data()+so,h[11]);get(f,ref->data()+ro,h[12]);
   unsigned g=uint64_t(h[8])*h[9]>64;jobs[g].push_back({uint32_t(so),uint32_t(ro),h[3],h[4],h[5],h[6],h[7],h[8],h[9],h[10],int32_t(h[13]),int32_t(h[14])});expected[g].push_back({uint32_t(sad),int32_t(h[15]),int32_t(h[16])});so+=h[11];ro+=h[12];
  }
  upload(0,k,src);upload(1,k,ref);size_t pos[2]={};
  while(pos[0]<jobs[0].size()||pos[1]<jobs[1].size()){
   std::vector<ReadyHmeBatch> batch;
   for(unsigned g=0;g<2;g++){size_t n=std::min<size_t>(32,jobs[g].size()-pos[g]);if(!n)continue;size_t begin=pos[g];
    batch.push_back({++seq,{0,Id(k)},{1,Id(k)},g?HmeRoute::large_gpu:HmeRoute::small_gpu,g?large:small,{jobs[g].begin()+begin,jobs[g].begin()+begin+n},
    [&,g,begin,n](auto a){need(a.size()==n,"result length");for(size_t i=0;i<n;i++){auto x=a[i],e=expected[g][begin+i];need(x.sad==e.sad&&x.x==e.x&&x.y==e.y,"native SAD/MV");++total;}}});pos[g]+=n;
   }
   if(waves==0){
    auto wrong=p.admitted;--wrong[Resource::task_slots];MixedQueueOptions q{};q.external_ledger=&ledger;
    MixedWork dummy{999,c,{},{},{},[]{return true;},[](const Operation&)->std::unique_ptr<CompletionEvent>{throw std::logic_error("must not launch");},{},{}};
    reject([&]{execute_mixed_frontier(wrong,std::span(&dummy,1),false,q);});
    need(ledger.live()==0&&ledger.used()==Credits{},"rejected ledger mutation");
   }
   auto st=run_ready_hme(u,ledger,batch);need(st.completed==batch.size()&&st.terminal==Credits{},"wave terminal");peak=std::max(peak,st.peak_active);++waves;
  }
  for(unsigned i=0;i<2;i++){u->seal(i,k);u->commit(i,k);u->retire(i,k);}
 }
 need(total==302&&ledger.used()==Credits{}&&u->idle(),"coverage");
 // Inject actual provider launch failure after reader acquisition.
 upload(0,3,src);upload(1,3,ref);failure(1);bool consumed=false;
 ReadyHmeBatch bad{++seq,{0,3},{1,3},HmeRoute::small_gpu,small,{{0,0,64,64,64,4,4,4,4,0,0,0}},[&](auto){consumed=true;}};
 reject([&]{run_ready_hme(u,ledger,std::span(&bad,1));});need(!consumed&&small->failed()&&ledger.live(),"failure published");
 u->seal(0,3);u->commit(0,3);reject([&]{u->retire(0,3);});bad.provider.reset();small.reset();large.reset();u.reset();
 need(s->close(true)&&live()==0,"abort");
 std::cout<<"RESIDENT_READY_HME_PASS exact="<<total<<" waves="<<waves<<" peak_active="<<peak<<" uploads="<<uploads<<" failed_reader_blocks_retire=1 terminal_handles="<<live()<<"\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

#include "typed_device_session.hpp"
#include <chrono>
#include <fstream>
#include <iostream>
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
int main(int argc,char**argv){try{
 coeff_need(argc==7,"usage: 2 rdoq files 2 fused files rdoq.ptx fused.ptx");
 CudaDriver api;coeff_need(!dlsym(api.lib,"r9_fake_live"),"physical driver required");
 auto load=[](const char*path){std::ifstream f(path,std::ios::binary|std::ios::ate);coeff_need(bool(f),"PTX open");auto n=f.tellg();coeff_need(n>0&&n<16*1024*1024,"PTX size");std::vector<char>v(size_t(n)+1);f.seekg(0);coeff_need(bool(f.read(v.data(),n)),"PTX read");return v;};
 auto rd=load(argv[5]),fu=load(argv[6]);std::array<ModuleSpec,2>mods{{{rd,{"r9_rdoq_batch"}},{fu,{"r9_fused_coeff"}}}};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=8<<20;p.admitted[Resource::pinned_bytes]=8<<20;p.admitted[Resource::host_bytes]=10<<20;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=1;
 std::array<LaneRequest,1>req{{{LaneKind::coeff,32}}};
 auto session=TypedDeviceSession::open(api,42,p,req,{},65536,0,mods);auto provider=session->coeff(0);auto caps=p.admitted;
 unsigned counts[2]={},batches[2]={};uint64_t elapsed[2]={};

 for(int k=1;k<=4;++k){auto kind=k<=2?CoeffKind::rdoq:CoeffKind::fused;unsigned mode=k>2;std::ifstream f(argv[k],std::ios::binary);coeff_need(bool(f),"open");std::vector<Record>records;
  auto run=[&]{
   if(records.empty())return;
   std::vector<CoeffInput> in;for(auto&r:records)in.push_back({r.job,r.p,r.c,r.q,r.d,r.s,&r.cost,&r.ec});
   auto w=provider->prepare(1,kind,in,[&](CoeffOutput out){
    size_t off=0;
    for(unsigned i=0;i<records.size();++i){auto&r=records[i];auto n=r.c.size();
     coeff_need(std::equal(r.qe.begin(),r.qe.end(),out.q.begin()+off)&&std::equal(r.de.begin(),r.de.end(),out.dq.begin()+off),"q/dq");
     if(mode)coeff_need(std::memcmp(&out.fused[i],&r.expected,sizeof(FuseResult))==0,"fused result");
     else coeff_need(out.eobs[i]==r.expected.eob,"EOB");
     off+=n;++counts[mode];
    }
   });
   auto start=std::chrono::steady_clock::now();auto s=execute_mixed_frontier(caps,std::span(&w,1),false);
   elapsed[mode]+=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-start).count();
   coeff_need(s.completed==1&&s.terminal==Credits{}&&provider->idle(),"terminal");++batches[mode];records.clear();
  };
  while(f.peek()!=EOF){records.push_back(read(f,kind));if(records.size()==32)run();}run();
 }
 coeff_need(counts[0]==510&&counts[1]==510,"coverage");provider.reset();coeff_need(session->close(),"cleanup");auto stats=session->backing_stats();coeff_need(!stats.allocated_device&&!stats.allocated_pinned,"backing residual");
 std::cout<<"PHYSICAL_COEFF_PASS RDOQ="<<counts[0]<<" batches="<<batches[0]<<" wave_us="<<elapsed[0]<<" FUSED="<<counts[1]<<" batches="<<batches[1]<<" wave_us="<<elapsed[1]<<" terminal_bytes="<<stats.allocated_device+stats.allocated_pinned<<std::endl;return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

#include "coeff_provider.hpp"
#include <fstream>
#include <iostream>
using namespace r9svt;using namespace hetero;
template<class T>void get(std::ifstream&f,T*p,size_t n){coeff_need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
template<class F>void reject(F f){bool ok=false;try{f();}catch(const std::exception&){ok=true;}coeff_need(ok,"expected rejection");}
struct Fake{
 void* rd;unsigned launches=0,polls=0,drains=0;bool fail=false;uint64_t hbytes=0,dbytes=0;
 int h2d(uint64_t d,const void*s,size_t n,void*){memcpy(reinterpret_cast<void*>(d),s,n);hbytes+=n;return 0;}
 int d2h(void*d,uint64_t s,size_t n,void*){memcpy(d,reinterpret_cast<void*>(s),n);dbytes+=n;return 0;}
 int launch(void*fn,unsigned gx,unsigned,unsigned,unsigned bx,unsigned,unsigned,unsigned,void*,void**a,void**){
  ++launches;if(fail)return 719;auto addr=[&](int i){return *static_cast<uint64_t*>(a[i]);};unsigned n=*static_cast<unsigned*>(a[1]);coeff_need(gx==(n+127)/128&&bx==128,"launch dims");
  auto*c=reinterpret_cast<const TranLow*>(addr(2));auto*q=reinterpret_cast<TranLow*>(addr(3));auto*d=reinterpret_cast<TranLow*>(addr(4));auto*s=reinterpret_cast<const int16_t*>(addr(5));
  if(fn==rd){auto*j=reinterpret_cast<RdoqDesc*>(addr(0));auto*p=reinterpret_cast<const int16_t*>(addr(6));auto*r=reinterpret_cast<const LvMapCoeffCost*>(addr(8));auto*e=reinterpret_cast<const LvMapEobCost*>(addr(9));auto*out=reinterpret_cast<uint16_t*>(addr(10));
   for(unsigned i=0;i<n;++i){auto z=j[i];uint16_t eob=z.txb.eob;optimize(z.txb,c+z.coeff_off,q+z.coeff_off,d+z.coeff_off,&eob,s+z.scan_off,p+z.dq_off,nullptr,r+z.rate_index,e+z.eob_rate_index);out[i]=eob;}
  }else{auto*j=reinterpret_cast<FusedDesc*>(addr(0));auto*p=reinterpret_cast<const QuantParams*>(addr(6));auto*r=reinterpret_cast<const LvMapCoeffCost*>(addr(7));auto*e=reinterpret_cast<const LvMapEobCost*>(addr(8));auto*out=reinterpret_cast<FuseResult*>(addr(9));
   for(unsigned i=0;i<n;++i){auto z=j[i];out[i]=fuse(z.job,p[z.quant_index],c+z.coeff_off,q+z.coeff_off,d+z.coeff_off,s+z.scan_off,r+z.rate_index,e+z.eob_rate_index);}
  }return 0;
 }
 int record(void*,void*){polls=0;return 0;}int query(void*){return polls++?0:600;}int ctx_sync(){++drains;return 0;}
};
template class r9svt::CoeffProvider<hetero::CudaDriver>;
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
 coeff_need(argc==5,"usage: 2 rdoq files 2 fused files");int rd=1,fu=2,st=3,ev=4;Fake api{&rd};std::vector<uint64_t> host(131072),dev(131072);
 CoeffSlot slot{reinterpret_cast<uintptr_t>(dev.data()),{reinterpret_cast<uint8_t*>(host.data()),host.size()*8},&st,&ev};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=1<<20;p.admitted[Resource::pinned_bytes]=1<<20;p.admitted[Resource::host_bytes]=2<<20;
 auto provider=std::make_shared<CoeffProvider<Fake>>(api,slot,&rd,&fu,p);Credits caps{};caps[Resource::task_slots]=caps[Resource::event_slots]=2;caps[Resource::host_bytes]=1<<20;
 unsigned counts[2]={},batches[2]={};std::function<bool()> old_available;std::function<void()>old_finalize;
 Record last;
 for(int k=1;k<argc;++k){auto kind=k<=2?CoeffKind::rdoq:CoeffKind::fused;unsigned mode=k>2;std::ifstream f(argv[k],std::ios::binary);coeff_need(bool(f),"open");std::vector<Record>records;
  auto run=[&]{
   if(records.empty())return;
   std::vector<CoeffInput> in;for(auto&r:records)in.push_back({r.job,r.p,r.c,r.q,r.d,r.s,&r.cost,&r.ec});
   auto w=provider->prepare(1,kind,in,[&](CoeffOutput out){
    coeff_need(api.polls>=2,"visibility");size_t off=0;
    for(unsigned i=0;i<records.size();++i){auto&r=records[i];auto n=r.c.size();
     coeff_need(std::equal(r.qe.begin(),r.qe.end(),out.q.begin()+off)&&std::equal(r.de.begin(),r.de.end(),out.dq.begin()+off),"q/dq");
     if(mode)coeff_need(std::memcmp(&out.fused[i],&r.expected,sizeof(FuseResult))==0,"fused result");
     else coeff_need(out.eobs[i]==r.expected.eob,"EOB");
     off+=n;++counts[mode];
    }
   });
   if(old_available){coeff_need(!old_available(),"stale generation");reject(old_finalize);}old_available=w.available;old_finalize=w.finalize;
   auto s=execute_mixed_frontier(caps,std::span(&w,1),false);coeff_need(s.completed==1&&s.terminal==Credits{}&&provider->idle(),"terminal");++batches[mode];last=records.back();records.clear();
  };
  while(f.peek()!=EOF){records.push_back(read(f,kind));if(records.size()==32)run();}run();
 }
 auto j=CoeffInput{last.job,last.p,last.c,last.q,last.d,last.s,&last.cost,&last.ec};bool consumed=false;auto cb=[&](auto){consumed=true;};
 auto limited=p;limited.admitted[Resource::host_bytes]=1<<20;auto no_control=std::make_shared<CoeffProvider<Fake>>(api,slot,&rd,&fu,limited);reject([&]{no_control->prepare(1,CoeffKind::fused,std::span(&j,1),cb);});
 auto alias=j;alias.coeff={reinterpret_cast<const TranLow*>(slot.pinned.data()),j.coeff.size()};reject([&]{provider->prepare(1,CoeffKind::fused,std::span(&alias,1),cb);});
 auto bad=j;bad.job.txb.n=1025;reject([&]{provider->prepare(1,CoeffKind::fused,std::span(&bad,1),cb);});auto scan=last.s;scan[0]=scan[1];bad=j;bad.scan=scan;reject([&]{provider->prepare(1,CoeffKind::fused,std::span(&bad,1),cb);});
 auto w=provider->prepare(1,CoeffKind::fused,std::span(&j,1),cb);reject([&]{provider->prepare(2,CoeffKind::fused,std::span(&j,1),cb);});api.fail=true;reject([&]{execute_mixed_frontier(caps,std::span(&w,1),false);});coeff_need(provider->failed()&&!consumed&&api.drains&&provider->drain_failed(),"failure");
 std::cout<<"COEFF_PROVIDER_TEST_DOUBLE RDOQ="<<counts[0]<<" batches="<<batches[0]<<" FUSED="<<counts[1]<<" batches="<<batches[1]<<" h2d_bytes="<<api.hbytes<<" d2h_bytes="<<api.dbytes<<" launches="<<api.launches<<" drains="<<api.drains<<"\nSCOPE_SCAN_CONTROL_BUDGET_STAGING_ALIAS_BUSY_GENERATION_FAULT_PASS\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}

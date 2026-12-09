#include "gav1/mixed_raster.hpp"
#include "gav1/resident_numeric.hpp"
#include <algorithm>
#include <chrono>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
using Bytes=std::vector<uint8_t>;
void need(bool b,const char* s){if(!b)throw std::runtime_error(s);}
void put(Bytes& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;++i)b.push_back((v>>(8*i))&255);}
void write(const std::string& p,const Bytes& b){std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(b.data()),b.size());need(bool(f),"write");}
int main(int argc,char** argv){
 try{
  need(argc==7||argc==8,"usage algorithm source width height prefix cubin [fault|late-fault]");
  const std::string mode=argc==8?argv[7]:"reference";
  const bool shared=mode=="intra-shared"||mode=="intra-fault"||mode=="intra-late-fault",intra=mode=="intra"||shared;
  const bool key_fault=mode=="intra-fault"||mode=="intra-late-fault";
  const bool parallel=mode=="parallel",late=mode=="late-fault",fault=late||mode=="fault";
  need(mode=="reference"||parallel||fault||intra,"mode");
  unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]);need((w==640&&h==384)||(w==1920&&h==1080),"geometry");
  Bytes a(w*h*3/2),b(a.size());std::ifstream in(argv[2],std::ios::binary);in.read(reinterpret_cast<char*>(a.data()),a.size());need(size_t(in.gcount())==a.size(),"I");in.read(reinterpret_cast<char*>(b.data()),b.size());need(size_t(in.gcount())==b.size(),"P");
  auto host=hetero::discover_host(1);hetero::HostPolicy policy{};policy.reserve_bytes=8ULL*1024*1024*1024;policy.ceilings[hetero::Resource::host_bytes]=256ULL*1024*1024;policy.ceilings[hetero::Resource::cpu_lanes]=1;policy.ceilings[hetero::Resource::task_slots]=policy.ceilings[hetero::Resource::event_slots]=8;
  auto profile=hetero::admit_host(host,policy);
  std::unique_ptr<gav1::ResidentNumericSession> gpu,key_gpu;
  gav1::ResidentNumericStats key_stats{};
  auto create_p=[&]{gpu=std::make_unique<gav1::ResidentNumericSession>(argv[6],host,profile,parallel?gav1::ResidentNumericStrategy::sm70_parallel_projection:gav1::ResidentNumericStrategy::reference);};
  auto start=std::chrono::steady_clock::now();
  if(!intra)create_p();
  unsigned key_attempts=0;
  gav1::IntraAnalysisExecutor key_batch;
  if(intra)key_batch=[&](auto regions){++key_attempts;return key_gpu->execute_intra(regions,key_fault&&key_attempts==(mode=="intra-late-fault"?2u:1u));};
  bool bound=false,injected=false;uint64_t attempts=0,commits=0,numeric=0,windows=0;
  gav1::NumericBatchExecutor batch=[&](auto regions){++attempts;injected=fault&&attempts==(late?2u:1u);return gpu->execute(regions,injected);};
  gav1::DeclaredGopOutput result;
  try{
   result=gav1::encode_ip_declared(1,w,h,a,b,argv[1],[&](const hetero::SemanticWindow& window,const gav1::InterFrontier& f,std::span<const hetero::Id> ids){
    need(window.required_predecessor==windows,"window order");++windows;
    auto stage=f.tasks.front().stage;
    if(stage==gav1::InterStage::numeric||stage==gav1::InterStage::intra_rd){
     if(f.split_rd){if(!bound){if(key_gpu&&shared){key_stats=key_gpu->begin_inter(w,h,f.bindings);gpu=std::move(key_gpu);}else{if(key_gpu){need(key_gpu->close(),"intra close");key_stats=key_gpu->stats();key_gpu.reset();create_p();}gpu->bind(w,h,f.bindings);}bound=true;}auto m=gav1::execute_mixed_raster(window,f,ids,host,profile);commits+=m.rd.normative_commits;numeric+=m.numeric_bodies;}
     else {if(f.intra_prepare){if(!key_gpu){key_gpu=std::make_unique<gav1::ResidentNumericSession>(argv[6],host,profile,gav1::ResidentNumericStrategy::intra_anchor_analysis);key_gpu->bind(w,h,f.bindings);}f.intra_prepare();}gav1::execute_cpu_raster(window,f,ids,host,profile);}
    }else{
     std::set<hetero::Id> done;
     while(done.size()<ids.size()){
      size_t pos=ids.size();for(size_t i=0;i<ids.size();++i){if(done.contains(ids[i]))continue;bool ok=true;for(auto e:window.graph.edges)if(e.to==ids[i]&&!done.contains(e.from))ok=false;if(ok){pos=i;break;}}
      need(pos<ids.size(),"host precedence");f.tasks[pos].run();done.insert(ids[pos]);
     }
    }
   },true,{},gav1::InverseResultMode::full,4,batch,key_batch);
  }catch(const std::logic_error& e){
   if(key_fault){
    if(!key_gpu||gpu||std::string(e.what())!="provider failed"||!key_gpu->failed()||!key_gpu->close()||key_gpu->stats().batches!=uint64_t(mode=="intra-late-fault")||!result.key.packet.empty()||!result.inter.packet.empty())throw;
    bool rejected=false;try{gav1::InverseRegion x{0,0,0,16};key_gpu->execute_intra({&x,1});}catch(const std::runtime_error&){rejected=true;}
    need(rejected,"poisoned intra retry");std::cout<<"{\"actual_intra_fault\":true,\"retry_rejected\":true,\"no_partial_gop\":true,\"completed_batches\":"<<key_gpu->stats().batches<<"}\n";return 0;
   }
   if(!fault||!injected||std::string(e.what())!="provider failed"||!gpu->failed()||!gpu->close()||gpu->stats().batches!=uint64_t(late)||!result.key.packet.empty()||!result.inter.packet.empty())throw;
   bool rejected=false;try{gav1::InverseRegion x{0,0,0,16};gpu->execute({&x,1});}catch(const std::runtime_error&){rejected=true;}
   need(rejected,"poisoned retry");std::cout<<"{\"actual_gpu_fault\":true,\"retry_rejected\":true,\"no_partial_gop\":true,\"completed_batches\":"<<gpu->stats().batches<<"}\n";return 0;
  }
  need(!fault&&!key_fault&&gpu->close()&&!gpu->failed(),"numeric close");
  auto& p=result.inter;auto& k=result.key;auto& g=gpu->stats();
  if(intra)need(!key_gpu&&key_stats.regions==k.native_unique&&k.native_region_reused&&key_stats.launches==key_stats.batches&&key_stats.pool_uploads==1,"intra analysis actual counts");
  need(result.published_frames==2&&result.reference_imports==1&&result.generations==windows&&commits==p.sb&&numeric==p.sb&&g.regions==p.native_unique&&p.native_unique+p.native_region_reused==p.prepared&&p.native_conditional_reused<=p.conditional&&g.batches==attempts&&g.launches==4*g.batches&&g.pool_uploads==1&&g.proofs==4*g.batches+1&&g.transfers==2*g.batches+1&&g.retired==5*g.batches+1&&hetero::swap_quiet(host,hetero::discover_host(2)),"native chain actual counts");
  auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
  Bytes ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,2,4);put(ivf,0,4);
  for(auto* z:{&k,&p}){put(ivf,z->packet.size(),4);put(ivf,z==&k?0:1,8);ivf.insert(ivf.end(),z->packet.begin(),z->packet.end());}
  Bytes rec=k.visible_recon;rec.insert(rec.end(),p.visible_recon.begin(),p.visible_recon.end());std::string pre=argv[5];
  write(pre+".ivf",ivf);write(pre+".yuv",rec);write(pre+".ledger",p.canonical);write(pre+".proposals",p.proposals);write(pre+".tile",p.tile);write(pre+"-key.ledger",k.canonical);write(pre+"-key.proposals",k.proposals);write(pre+"-key.tile",k.tile);
  std::cout<<"{\"strategy\":\""<<(parallel?"sm70_parallel_projection":"reference")<<"\",\"regions\":"<<g.regions<<",\"shared_context\":"<<(shared?"true":"false")<<",\"intra_regions\":"<<key_stats.regions<<",\"intra_consumed\":"<<k.native_region_reused<<",\"intra_launches\":"<<key_stats.launches<<",\"intra_h2d\":"<<key_stats.h2d<<",\"intra_d2h\":"<<key_stats.d2h<<",\"intra_gpu_ns\":"<<key_stats.wall_ns<<",\"batches\":"<<g.batches<<",\"launches\":"<<g.launches<<",\"transfers\":"<<g.transfers<<",\"proofs\":"<<g.proofs<<",\"retired\":"<<g.retired<<",\"h2d\":"<<g.h2d<<",\"d2h\":"<<g.d2h<<",\"active_candidates\":"<<g.active_candidates<<",\"eligible_candidates\":"<<g.eligible_candidates<<",\"pool_uploads\":"<<g.pool_uploads<<",\"gpu_wall_ns\":"<<g.wall_ns<<",\"peak_device\":"<<g.device_peak<<",\"peak_pinned\":"<<g.pinned_peak<<",\"logical_mandatory\":"<<p.prepared<<",\"mandatory_region_reused\":"<<p.native_region_reused<<",\"conditional_region_reused\":"<<p.native_conditional_reused<<",\"conditional_cpu\":"<<(p.conditional-p.native_conditional_reused)<<",\"normative_commits\":"<<commits<<",\"wall_ns\":"<<ns<<"}\n";
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}

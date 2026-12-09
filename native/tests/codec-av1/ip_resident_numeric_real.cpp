#include "gav1/mixed_raster.hpp"
#include "gav1/resident_numeric.hpp"
#include "hetero/bounded_group.hpp"
#include "hetero/bounded_prefetch.hpp"
#include <algorithm>
#include <chrono>
#include <fstream>
#include <iostream>
#include <set>
#include <atomic>
#include <thread>
#include <sstream>
#include <filesystem>
#include <sched.h>
#include <stdexcept>
using Bytes=std::vector<uint8_t>;
void need(bool b,const char* s){if(!b)throw std::runtime_error(s);}
void put(Bytes& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;++i)b.push_back((v>>(8*i))&255);}
void write(const std::string& p,const Bytes& b){std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(b.data()),b.size());need(bool(f),"write");}
int run_one(int argc,char** argv,std::shared_ptr<gav1::ResidentNumericContext> common={},std::ostream& out=std::cout,uint64_t pair_index=0,std::unique_ptr<gav1::ResidentNumericSession>* retained=nullptr,std::span<const uint8_t> prefetched={},bool allow_swap_in=false){
 try{
  need(argc==7||argc==8,"usage algorithm source width height prefix cubin [fault|late-fault]");
  const std::string mode=argc==8?argv[7]:"reference";
  const bool shared=mode=="intra-shared"||mode=="intra-fault"||mode=="intra-late-fault",intra=mode=="intra"||shared;
  const bool key_fault=mode=="intra-fault"||mode=="intra-late-fault";
  const bool parallel=mode=="parallel",late=mode=="late-fault",fault=late||mode=="fault";
  need(mode=="reference"||parallel||fault||intra,"mode");
  need(!retained||(common&&shared),"persistent mode scope");
  unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]);need((w==640&&h==384)||(w==1920&&h==1080),"geometry");
  const size_t frame_bytes=size_t(w)*h*3/2;
  Bytes local;
  if(prefetched.empty()){
   local.resize(frame_bytes*2);std::ifstream in(argv[2],std::ios::binary);need(bool(in),"source open");
   in.seekg(static_cast<std::streamoff>(pair_index*local.size()));need(bool(in),"source offset");
   in.read(reinterpret_cast<char*>(local.data()),local.size());need(size_t(in.gcount())==local.size(),"I/P input");
   prefetched=local;
  }
  need(prefetched.size()==frame_bytes*2,"prefetched I/P extent");
  const auto a=prefetched.first(frame_bytes),b=prefetched.subspan(frame_bytes);
  auto host=hetero::discover_host(1);hetero::HostPolicy policy{};policy.reserve_bytes=8ULL*1024*1024*1024;policy.ceilings[hetero::Resource::host_bytes]=256ULL*1024*1024;policy.ceilings[hetero::Resource::cpu_lanes]=1;policy.ceilings[hetero::Resource::task_slots]=policy.ceilings[hetero::Resource::event_slots]=8;
  auto profile=hetero::admit_host(host,policy);
  std::unique_ptr<gav1::ResidentNumericSession> gpu,key_gpu;
  gav1::ResidentNumericStats key_stats{};
  const bool reused=retained&&bool(*retained);
  if(retained)need(profile.cpu_ids.size()==1&&profile.admitted[hetero::Resource::host_bytes]==256ULL*1024*1024&&sched_getcpu()==profile.cpu_ids.front(),"persistent host admission");
  gav1::ResidentNumericLifecycle before{};
  if(reused){key_gpu=std::move(*retained);before=key_gpu->lifecycle();need(!key_gpu->failed()&&before.sealed_gops,"retained session scope");}
  auto create_p=[&]{gpu=std::make_unique<gav1::ResidentNumericSession>(argv[6],host,profile,parallel?gav1::ResidentNumericStrategy::sm70_parallel_projection:gav1::ResidentNumericStrategy::reference,common);};
  auto start=std::chrono::steady_clock::now();
  if(!intra)create_p();
  const bool early=common&&common->resident_input();
  if(early){need(intra&&retained,"resident ingress scope");if(!key_gpu)key_gpu=std::make_unique<gav1::ResidentNumericSession>(argv[6],host,profile,gav1::ResidentNumericStrategy::intra_anchor_analysis,common);key_gpu->preload(w,h,a,b);}
  unsigned key_attempts=0;bool key_bound=false;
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
     else {if(f.intra_prepare){if(!key_gpu)key_gpu=std::make_unique<gav1::ResidentNumericSession>(argv[6],host,profile,gav1::ResidentNumericStrategy::intra_anchor_analysis,common);if(!key_bound){key_gpu->bind(w,h,f.bindings);key_bound=true;}f.intra_prepare();}gav1::execute_cpu_raster(window,f,ids,host,profile);}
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
    need(rejected,"poisoned intra retry");out<<"{\"actual_intra_fault\":true,\"retry_rejected\":true,\"no_partial_gop\":true,\"completed_batches\":"<<key_gpu->stats().batches<<"}\n";return 0;
   }
   if(!fault||!injected||std::string(e.what())!="provider failed"||!gpu->failed()||!gpu->close()||gpu->stats().batches!=uint64_t(late)||!result.key.packet.empty()||!result.inter.packet.empty())throw;
   bool rejected=false;try{gav1::InverseRegion x{0,0,0,16};gpu->execute({&x,1});}catch(const std::runtime_error&){rejected=true;}
   need(rejected,"poisoned retry");out<<"{\"actual_gpu_fault\":true,\"retry_rejected\":true,\"no_partial_gop\":true,\"completed_batches\":"<<gpu->stats().batches<<"}\n";return 0;
  }
  need(!fault&&!key_fault&&gpu&&!gpu->failed(),"numeric terminal");
  gav1::ResidentNumericStats g;
  if(retained)g=gpu->seal_inter_for_next_gop();
  else{need(gpu->close()&&!gpu->failed(),"numeric close");g=gpu->stats();}
  auto life=gpu->lifecycle();
  if(retained)need(life.sealed_gops==before.sealed_gops+1&&(!reused||((common->pooled()||life.allocations==before.allocations)&&life.reuses>before.reuses)),"persistent backing reuse");
  auto& p=result.inter;auto& k=result.key;
  if(intra)need(!key_gpu&&key_stats.regions==k.native_unique&&k.native_region_reused&&key_stats.launches==key_stats.batches&&key_stats.pool_uploads==unsigned(!early),"intra analysis actual counts");
  need(result.published_frames==2&&result.reference_imports==1&&result.generations==windows&&commits==p.sb&&numeric==p.sb&&g.regions==p.native_unique&&p.native_unique+p.native_region_reused==p.prepared&&p.native_conditional_reused<=p.conditional&&g.batches==attempts&&g.launches==4*g.batches&&g.pool_uploads==unsigned(!early)&&g.proofs==4*g.batches+unsigned(!early)&&g.transfers==2*g.batches+unsigned(!early)&&g.retired==(5+unsigned(common&&common->shared_assets()))*g.batches+unsigned(!early),"native chain actual counts");
  const auto terminal_host=hetero::discover_host(2);
  need(host.swap_counters_known&&terminal_host.swap_counters_known&&terminal_host.swap_in>=host.swap_in&&terminal_host.swap_out==host.swap_out&&(allow_swap_in||terminal_host.swap_in==host.swap_in),"native chain swap quiet");
  need(g.peak_stage_pending>=1&&g.peak_stage_pending<=2&&g.dual_upload_batches<=1&&key_stats.dual_upload_batches<=1,"stage receipt bounds");
  if(early){const uint64_t extent=uint64_t(w)*((h+63)/64*64)*3/2;need(key_stats.early_h2d==2*extent&&key_stats.early_uploads==1&&g.early_h2d==extent&&g.early_uploads==1,"resident ingress receipt");}
  auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
  Bytes ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,2,4);put(ivf,0,4);
  for(auto* z:{&k,&p}){put(ivf,z->packet.size(),4);put(ivf,z==&k?0:1,8);ivf.insert(ivf.end(),z->packet.begin(),z->packet.end());}
  Bytes rec=k.visible_recon;rec.insert(rec.end(),p.visible_recon.begin(),p.visible_recon.end());std::string pre=argv[5];
  write(pre+".ivf",ivf);write(pre+".yuv",rec);write(pre+".ledger",p.canonical);write(pre+".proposals",p.proposals);write(pre+".tile",p.tile);write(pre+"-key.ledger",k.canonical);write(pre+"-key.proposals",k.proposals);write(pre+"-key.tile",k.tile);
  out<<"{\"strategy\":\""<<(parallel?"sm70_parallel_projection":"reference")<<"\",\"regions\":"<<g.regions<<",\"shared_context\":"<<(shared?"true":"false")<<",\"intra_regions\":"<<key_stats.regions<<",\"intra_consumed\":"<<k.native_region_reused<<",\"intra_launches\":"<<key_stats.launches<<",\"intra_h2d\":"<<key_stats.h2d<<",\"intra_d2h\":"<<key_stats.d2h<<",\"intra_gpu_ns\":"<<key_stats.wall_ns<<",\"batches\":"<<g.batches<<",\"launches\":"<<g.launches<<",\"transfers\":"<<g.transfers<<",\"proofs\":"<<g.proofs<<",\"retired\":"<<g.retired<<",\"h2d\":"<<g.h2d<<",\"d2h\":"<<g.d2h<<",\"active_candidates\":"<<g.active_candidates<<",\"eligible_candidates\":"<<g.eligible_candidates<<",\"pool_uploads\":"<<g.pool_uploads<<",\"gpu_wall_ns\":"<<g.wall_ns<<",\"peak_device\":"<<g.device_peak<<",\"peak_pinned\":"<<g.pinned_peak<<",\"logical_mandatory\":"<<p.prepared<<",\"mandatory_region_reused\":"<<p.native_region_reused<<",\"conditional_region_reused\":"<<p.native_conditional_reused<<",\"conditional_cpu\":"<<(p.conditional-p.native_conditional_reused)<<",\"normative_commits\":"<<commits<<",\"wall_ns\":"<<ns<<",\"persistent\":"<<(retained?"true":"false")<<",\"session_reused\":"<<(reused?"true":"false")<<",\"backing_allocations\":"<<life.allocations<<",\"backing_reuses\":"<<life.reuses<<",\"sealed_gops\":"<<life.sealed_gops<<",\"intra_peak_stage_pending\":"<<key_stats.peak_stage_pending<<",\"intra_dual_upload_batches\":"<<key_stats.dual_upload_batches<<",\"peak_stage_pending\":"<<g.peak_stage_pending<<",\"dual_upload_batches\":"<<g.dual_upload_batches<<",\"early_h2d\":"<<(key_stats.early_h2d+g.early_h2d)<<",\"early_uploads\":"<<(key_stats.early_uploads+g.early_uploads)<<",\"swap_in_delta\":"<<(terminal_host.swap_in-host.swap_in)<<",\"swap_out_delta\":"<<(terminal_host.swap_out-host.swap_out)<<",\"swap_in_diagnostic\":"<<(allow_swap_in?"true":"false")<<"}\n";
  if(retained)*retained=std::move(gpu);
  return 0;
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}

int main(int argc,char** argv){
 if(argc<2||(std::string(argv[1])!="--shared-gops"&&std::string(argv[1])!="--isolated-gops"&&std::string(argv[1])!="--shared-fault"&&std::string(argv[1])!="--shared-segments"&&std::string(argv[1])!="--isolated-segments"&&std::string(argv[1])!="--shared-group-fault"&&std::string(argv[1])!="--persistent-gops"&&std::string(argv[1])!="--persistent-segments"&&std::string(argv[1])!="--persistent-fault"&&std::string(argv[1])!="--pooled-gops"&&std::string(argv[1])!="--pooled-segments"&&std::string(argv[1])!="--pooled-fault"&&std::string(argv[1])!="--asset-gops"&&std::string(argv[1])!="--asset-segments"&&std::string(argv[1])!="--asset-fault"&&std::string(argv[1])!="--async-gops"&&std::string(argv[1])!="--async-segments"&&std::string(argv[1])!="--async-fault"&&std::string(argv[1])!="--prefetch-gops"&&std::string(argv[1])!="--prefetch-segments"&&std::string(argv[1])!="--prefetch-fault"&&std::string(argv[1])!="--fused-gops"&&std::string(argv[1])!="--fused-segments"&&std::string(argv[1])!="--fused-fault"&&std::string(argv[1])!="--event-gops"&&std::string(argv[1])!="--event-segments"&&std::string(argv[1])!="--event-fault"&&std::string(argv[1])!="--resident-gops"&&std::string(argv[1])!="--resident-segments"&&std::string(argv[1])!="--resident-fault"))return run_one(argc,argv);
 try{
  need(argc==9||argc==14||argc==15||argc==16,"usage group-mode lanes algorithm source width height prefix cubin [gop_count wait_us group_depth jobs_per_group share_loader [allow_smt [allow_swap_in]]]");
  const bool shared_fault=std::string(argv[1])=="--shared-fault";
  const bool resident_input=std::string(argv[1])=="--resident-gops"||std::string(argv[1])=="--resident-segments"||std::string(argv[1])=="--resident-fault";
  const bool event_fused=resident_input||std::string(argv[1])=="--event-gops"||std::string(argv[1])=="--event-segments"||std::string(argv[1])=="--event-fault";
  const bool fused=event_fused||std::string(argv[1])=="--fused-gops"||std::string(argv[1])=="--fused-segments"||std::string(argv[1])=="--fused-fault";
  const bool prefetch=fused||std::string(argv[1])=="--prefetch-gops"||std::string(argv[1])=="--prefetch-segments"||std::string(argv[1])=="--prefetch-fault";
  const bool async_mode=prefetch||std::string(argv[1])=="--async-gops"||std::string(argv[1])=="--async-segments"||std::string(argv[1])=="--async-fault";
  const bool assets=async_mode||std::string(argv[1])=="--asset-gops"||std::string(argv[1])=="--asset-segments"||std::string(argv[1])=="--asset-fault";
  const bool pooled=assets||std::string(argv[1])=="--pooled-gops"||std::string(argv[1])=="--pooled-segments"||std::string(argv[1])=="--pooled-fault";
  const bool persistent_fault=std::string(argv[1])=="--persistent-fault"||std::string(argv[1])=="--pooled-fault"||std::string(argv[1])=="--asset-fault"||std::string(argv[1])=="--async-fault"||std::string(argv[1])=="--prefetch-fault"||std::string(argv[1])=="--fused-fault"||std::string(argv[1])=="--event-fault"||std::string(argv[1])=="--resident-fault";
  const bool persistent=std::string(argv[1])=="--persistent-gops"||std::string(argv[1])=="--persistent-segments"||persistent_fault||pooled;
  const bool group_fault=std::string(argv[1])=="--shared-group-fault"||persistent_fault;
  const bool segments=std::string(argv[1])=="--shared-segments"||std::string(argv[1])=="--isolated-segments"||std::string(argv[1])=="--persistent-segments"||std::string(argv[1])=="--pooled-segments"||std::string(argv[1])=="--asset-segments"||std::string(argv[1])=="--async-segments"||std::string(argv[1])=="--prefetch-segments"||std::string(argv[1])=="--fused-segments"||std::string(argv[1])=="--event-segments"||std::string(argv[1])=="--resident-segments";
  const bool shared=std::string(argv[1])=="--shared-gops"||std::string(argv[1])=="--shared-segments"||shared_fault||group_fault||persistent;
  unsigned lanes=gav1::parse_tuning_unsigned(argv[2]);need(lanes>=1&&lanes<=16,"diagnostic lanes");
  unsigned requested_count=0;gav1::FusionTuning tuning{};bool share_loader=false,allow_smt=false,allow_swap_in=false;
  if(argc>=14){
   requested_count=gav1::parse_tuning_unsigned(argv[9]);
   tuning={gav1::parse_tuning_unsigned(argv[10]),gav1::parse_tuning_unsigned(argv[11]),gav1::parse_tuning_unsigned(argv[12])};
   const auto share=gav1::parse_tuning_unsigned(argv[13]);need(share<=1,"share loader flag");share_loader=share!=0;
  }
  if(argc>=15){const auto smt=gav1::parse_tuning_unsigned(argv[14]);need(smt<=1,"allow SMT flag");allow_smt=smt!=0;}
  if(argc==16){const auto flag=gav1::parse_tuning_unsigned(argv[15]);need(flag<=1&&event_fused&&!group_fault&&!shared_fault,"swap diagnostic scope");allow_swap_in=flag!=0;}
  const auto resolved=gav1::resolve_fusion_tuning(lanes,fused,event_fused,tuning);
  const unsigned host_lanes=gav1::required_host_lanes(lanes,prefetch,share_loader);
  cpu_set_t allowed;CPU_ZERO(&allowed);need(sched_getaffinity(0,sizeof(allowed),&allowed)==0,"affinity");
  std::vector<int> cores;for(int i=0;i<CPU_SETSIZE;++i)if(CPU_ISSET(i,&allowed))cores.push_back(i);
  need(cores.size()>=lanes&&(!shared_fault||lanes==1)&&(!group_fault||persistent_fault||lanes>=2)&&(!persistent_fault||lanes==1),"worker cores");
  const unsigned w=std::stoul(argv[5]),h=std::stoul(argv[6]);
  need((w==640&&h==384)||(w==1920&&h==1080),"group geometry");
  const uint64_t pair_bytes=uint64_t(w)*h*3,source_bytes=std::filesystem::file_size(argv[4]);
  need(source_bytes&&source_bytes%pair_bytes==0,"group source extent");
  const uint64_t count=gav1::resolve_group_count(lanes,segments,source_bytes/pair_bytes,requested_count);
  const auto start=std::chrono::steady_clock::now();
  const size_t buffers=prefetch?std::min<size_t>(count,2*lanes):0;
  const uint64_t prefetch_bytes=buffers*pair_bytes;
  const uint64_t prefetch_control=prefetch?8ULL*1024*1024:0;
  const uint64_t host_budget=lanes*256ULL*1024*1024+prefetch_bytes+prefetch_control;
  auto host=hetero::discover_host(1);hetero::HostPolicy group_policy{};group_policy.reserve_bytes=8ULL*1024*1024*1024;group_policy.allow_smt=allow_smt;group_policy.ceilings[hetero::Resource::host_bytes]=host_budget;group_policy.ceilings[hetero::Resource::cpu_lanes]=host_lanes;
  auto group_profile=hetero::admit_host(host,group_policy);
  need(group_profile.admitted[hetero::Resource::host_bytes]>=host_budget&&group_profile.admitted[hetero::Resource::cpu_lanes]>=host_lanes&&group_profile.cpu_ids.size()>=host_lanes,"group host credits");
  cores=group_profile.cpu_ids;
  const int loader_cpu=prefetch?cores.at(share_loader?0:lanes):-1;
  cores.resize(lanes);
  constexpr uint64_t mib=1024*1024;
  const hetero::GroupCapacity capacity{count,lanes,cores.size(),16,group_profile.admitted[hetero::Resource::host_bytes]-prefetch_bytes-prefetch_control,lanes*64*mib,lanes*16*mib,256*mib,64*mib,16*mib};
  need(hetero::bounded_group_lanes(capacity)==lanes,"group capacity");
  std::shared_ptr<gav1::ResidentNumericContext> common;
  if(shared)common=std::make_shared<gav1::ResidentNumericContext>(lanes,lanes*256ULL*1024*1024,lanes*64ULL*1024*1024,lanes*16ULL*1024*1024,pooled,assets?argv[8]:nullptr,async_mode,fused,event_fused,resident_input,tuning);
  if(shared_fault){
   cpu_set_t set;CPU_ZERO(&set);CPU_SET(cores.front(),&set);need(sched_setaffinity(0,sizeof(set),&set)==0,"fault affinity");
   std::string pre=std::string(argv[7])+"-fault",mode="intra-fault";
   char* args[]{argv[0],argv[3],argv[4],argv[5],argv[6],pre.data(),argv[8],mode.data()};
   need(run_one(8,args,common)==0&&common->failed(),"shared fault latch");
   pre=std::string(argv[7])+"-retry";mode="intra-shared";
   args[5]=pre.data();args[7]=mode.data();
   need(run_one(8,args,common)!=0&&common->close(),"shared poisoned retry");
   need(!std::filesystem::exists(pre+".ivf"),"retry publication");
   std::cout<<"SHARED_FAULT_REJECTED\n";return 0;
  }
  const std::filesystem::path stage=std::string(argv[7])+".staging",complete=std::string(argv[7])+".complete";
  need(!std::filesystem::exists(complete)&&std::filesystem::create_directory(stage),"group staging");
  std::vector<std::string> logs(count);
  std::vector<std::unique_ptr<gav1::ResidentNumericSession>> retained(lanes);
  std::atomic<bool> injected{false};
  std::ifstream source;
  std::unique_ptr<hetero::BoundedPrefetch> ingress;
  if(prefetch){
   source.open(argv[4],std::ios::binary);need(bool(source),"prefetch source open");
   ingress=std::make_unique<hetero::BoundedPrefetch>(count,pair_bytes,buffers,prefetch_bytes,[&](size_t i,std::span<uint8_t> bytes){
    if(!segments||i==0){source.seekg(0);need(bool(source),"prefetch source seek");}
    source.read(reinterpret_cast<char*>(bytes.data()),bytes.size());need(size_t(source.gcount())==bytes.size(),"prefetch short read");
   },[&]{
    cpu_set_t set;CPU_ZERO(&set);CPU_SET(loader_cpu,&set);need(sched_setaffinity(0,sizeof(set),&set)==0,"prefetch loader affinity");
   });
  }
  auto run=hetero::run_bounded_group(count,lanes,[&](size_t lane){
   try{cpu_set_t set;CPU_ZERO(&set);CPU_SET(cores[lane],&set);need(sched_setaffinity(0,sizeof(set),&set)==0,"worker affinity");}catch(...){if(ingress)ingress->cancel();throw;}
  },[&](size_t lane,size_t i){
   auto encode=[&](std::span<const uint8_t> input){
   std::string prefix=(stage/("g"+std::to_string(i))).string(),mode=group_fault&&i==(persistent_fault?1u:0u)?"intra-fault":"intra-shared";
   char* args[]{argv[0],argv[3],argv[4],argv[5],argv[6],prefix.data(),argv[8],mode.data()};
   std::ostringstream log;
   const int rc=run_one(8,args,common,log,segments?i:0,persistent?&retained[lane]:nullptr,input,allow_swap_in);
   if(group_fault&&i==(persistent_fault?1u:0u)){injected=(rc==0&&common->failed()&&log.str().find("actual_intra_fault")!=std::string::npos);throw std::runtime_error("group injected fault");}
   need(rc==0,"GOP worker failed");logs[i]=log.str();
   };
   try{if(ingress)ingress->with_item(i,encode);else encode({});}catch(...){if(ingress)ingress->cancel();throw;}
  },[&](size_t lane){
   try{if(retained[lane]){const bool ok=retained[lane]->close();retained[lane].reset();need(ok,"persistent owner close");}}catch(...){if(ingress)ingress->cancel();throw;}
  });
  const bool failed=run.failed;
  if(ingress){
   const auto p=ingress->finish(!failed);
   need(p.allocated_bytes==prefetch_bytes&&p.peak_occupied<=buffers&&p.peak_readers<=lanes,"prefetch capacity receipt");
   if(!failed)need(p.loaded==count&&p.consumed==count&&!p.cancelled&&!p.failed,"prefetch complete receipt");
   else need(p.cancelled,"prefetch cancellation receipt");
   std::cout<<"PREFETCH_RECEIPT "<<p.loaded<<" "<<p.consumed<<" "<<p.allocated_bytes<<" "<<p.peak_occupied<<" "<<p.peak_readers<<" "<<p.read_ns<<" "<<p.wait_ns<<" "<<p.cancelled<<" "<<p.failed<<"\n";
  }
  unsigned peak=common?common->peak_lanes():0;
  const bool poisoned=common&&common->failed();
  const bool closed=!common||common->close();
  if(pooled){const auto p=common->pool_stats();need(closed&&p.closed&&!p.live&&p.borrows==p.returns&&p.allocations==p.frees&&!p.device_bytes&&!p.pinned_bytes&&p.allocations<=lanes*(resident_input?9:7)&&p.reuses>0&&!p.quarantined,"pooled terminal receipt");
   std::cout<<"POOL_RECEIPT "<<p.allocations<<" "<<p.frees<<" "<<p.borrows<<" "<<p.reuses<<" "<<p.cross_owner_reuses<<" "<<p.peak_device<<" "<<p.peak_pinned<<"\n";}
  if(assets){auto a=common->asset_stats();need(closed&&a.module_loads==1&&a.table_uploads==1&&a.table_bytes==372064&&a.module_unloads==1&&a.table_frees==1,"shared assets terminal receipt");std::cout<<"ASSET_RECEIPT "<<a.module_loads<<" "<<a.table_uploads<<" "<<a.table_bytes<<" "<<a.module_unloads<<" "<<a.table_frees<<"\n";}
  if(event_fused){auto f=common->event_fused_stats();need(f.groups&&f.requests==f.completed+f.failed&&f.peak_inflight<=resolved.depth&&f.peak_jobs<=resolved.jobs&&!f.unsafe&&bool(f.failed)==group_fault,"event fusion terminal receipt");std::cout<<"EVENT_FUSED_RECEIPT "<<f.requests<<" "<<f.groups<<" "<<f.merged<<" "<<f.peak_inflight<<" "<<f.peak_jobs<<" "<<f.units<<" "<<f.launches<<" "<<f.descriptor_bytes<<" "<<f.completed<<" "<<f.failed<<"\n";
   if(!group_fault)need(f.proved_groups==f.groups&&f.sealed_full+f.sealed_pressure+f.sealed_deadline==f.groups&&f.poll_calls==f.pending_polls+f.proved_groups&&f.peak_outstanding<=lanes,"event timing accounting");
   std::cout<<"EVENT_TIMING_RECEIPT "<<f.collect_ns<<" "<<f.slot_wait_ns<<" "<<f.submit_ns<<" "<<f.proof_wait_ns<<" "<<f.max_queue_ns<<" "<<f.poll_calls<<" "<<f.pending_polls<<" "<<f.peak_outstanding<<" "<<f.sealed_full<<" "<<f.sealed_pressure<<" "<<f.sealed_deadline<<" "<<f.proved_groups<<"\n";}
  if(fused&&!event_fused){auto f=common->fused_stats();need(f.groups&&f.requests>=f.groups&&f.peak_jobs<=resolved.jobs&&!f.unsafe&&f.failed==group_fault,"fusion terminal receipt");std::cout<<"FUSED_RECEIPT "<<f.requests<<" "<<f.groups<<" "<<f.merged_groups<<" "<<f.peak_jobs<<" "<<f.units<<" "<<f.launches<<" "<<f.descriptor_bytes<<" "<<f.failed_groups<<"\n";}
  if(group_fault){need(injected&&failed&&poisoned&&closed&&!run.cleanup_failures&&!std::filesystem::exists(complete)&&(!persistent_fault||(run.completed==1&&run.started==2)),"group fail closed");std::cout<<"GROUP_FAULT_REJECTED\n";return 0;}
  if(run.error&&!group_fault)std::rethrow_exception(run.error);
  need(!failed&&!poisoned&&closed&&run.started==count&&run.completed==count,"GOP group failure");
  for(auto& log:logs)need(!log.empty(),"missing GOP");
  std::filesystem::rename(stage,complete);
  for(auto& log:logs)std::cout<<log;
  auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
  std::cout<<"GROUP "<<lanes<<" "<<shared<<" "<<peak<<" "<<ns<<"\n";
  std::cout<<"GROUP_TUNING "<<count<<" "<<lanes<<" "<<host_lanes<<" "<<share_loader<<" "<<loader_cpu<<" "<<resolved.wait_us<<" "<<resolved.depth<<" "<<resolved.jobs<<" "<<allow_smt<<" "<<group_profile.physical_cores<<" "<<group_profile.logical_cpus<<"\n";
  std::cout<<"GROUP_RECEIPT "<<run.started<<" "<<run.completed<<" "<<run.peak_active<<" "<<run.cleanup_failures<<"\n";
  return 0;
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}

// A physical diagnostic for the current wide compact provider.
// Run only under the existing external admitted GPU lease; this executable
// has no authority to acquire or bypass that lease.
#include "continuous_reference.hpp"
#include "gav1/native_quantizer.hpp"
#include "resident_cli.hpp"
#include <fstream>
#include <iostream>
#include <optional>
using namespace gav1;
using namespace gav1::cli;
int main(int argc,char** argv){
 try{
  require(argc==6,"usage: algorithm source cubin first|second q");
  set_native_qindex(std::stoul(argv[5]));
  const bool cpu_key=!native_gpu_intra();
  const std::string mode=argv[4];
  require(mode=="first"||mode=="second","fault position");
  constexpr unsigned w=1920,h=1080,count=3;
  constexpr size_t bytes=size_t(w)*h*3/2;
  std::ifstream input(argv[2],std::ios::binary);
  require(bool(input),"source input");
  auto host=hetero::discover_host(1);
  auto profile=resident_host_profile(host,1);
  require(sched_getcpu()==profile.cpu_ids.front(),"fault CPU affinity");
  auto ctx=std::make_shared<ResidentNumericContext>(1,256*mib,64*mib,16*mib,true,argv[3],true,true,true,false,FusionTuning{},true);
  std::unique_ptr<ResidentNumericSession> session;
  unsigned reads=0,sinks=0,p_batches=0;
  const unsigned trigger=mode=="first"?1:2;
  bool bound=false,injected=false,threw=false;
  NumericBatchExecutor numeric=[&](auto regions){
   require(session&&bound&&reads==2,"P provider state");
   ++p_batches;
   injected=p_batches==trigger;
   return session->execute(regions,injected);
  };
  IntraAnalysisExecutor intra=[&](auto regions){
   require(!cpu_key&&session&&bound&&reads==1,"I provider state");
   return session->execute_intra(regions);
  };
  try{
   continuous_reference_gop(w,h,count,argv[1],
    [&](unsigned i){
     require(i==reads&&i<2,"no subsequent source after fault");
     ++reads;bound=false;
     if(!session&&(!cpu_key||i>0))session=std::make_unique<ResidentNumericSession>(argv[3],host,profile,i==0?ResidentNumericStrategy::intra_anchor_analysis:ResidentNumericStrategy::reference,ctx);
     std::vector<uint8_t> raw(bytes);
     input.read(reinterpret_cast<char*>(raw.data()),raw.size());
     require(size_t(input.gcount())==raw.size(),"source extent");
     return raw;
    },
    [&](unsigned i,const KeyOutput& out){
     require(i==0&&sinks==0&&!out.packet.empty()&&(cpu_key?(!session&&!bound):(session&&bound)),"no failed P publication");
     ++sinks;if(session)session->advance_compact_frame();
    },{},8,numeric,cpu_key?IntraAnalysisExecutor{}:intra,
    [&](const InterFrontier& f){
     if(cpu_key&&reads==1){require(!session&&!f.numeric_group&&!f.intra_prepare,"CPU I ownership");for(auto& t:f.tasks){t.run();if(t.commit)t.commit();}return;}
     require(session&&!session->failed()&&!ctx->failed(),"live provider");
     auto stage=f.tasks.front().stage;
     if(stage==InterStage::numeric||stage==InterStage::intra_rd){
      if(!bound){session->bind(w,h,f.bindings);bound=true;}
      if(f.intra_prepare)f.intra_prepare();
      if(f.numeric_group)f.numeric_group();
     }else require(!f.numeric_group&&!f.intra_prepare,"host frontier");
     for(auto& t:f.tasks){
      if(!f.numeric_group||t.stage!=InterStage::numeric)t.run();
      if(t.commit)t.commit();
     }
    },false);
  }catch(const std::exception&){
   threw=true;
  }
  require(threw&&injected&&reads==2&&sinks==1&&p_batches==trigger&&session&&session->failed()&&ctx->failed(),"actual injected P failure");
  require(session->stats().batches==trigger-1,"failed batch cannot publish");
  bool rejected=false;try{InverseRegion x{0,0,0,16};session->execute({&x,1});}catch(const std::exception&){rejected=true;}
  require(rejected&&session->close(),"poisoned retry rejected and drained");session.reset();
  require(ctx->close(),"context drain");
  const auto pool=ctx->pool_stats();
  const auto assets=ctx->asset_stats();
  const auto ev=ctx->event_fused_stats();
  require(pool.closed&&!pool.live&&!pool.quarantined&&pool.allocations==pool.frees&&pool.borrows==pool.returns&&!pool.device_bytes&&!pool.pinned_bytes,"pool retirement");
  require(assets.module_loads==1&&assets.module_unloads==1&&assets.table_uploads==1&&assets.table_frees==1,"asset retirement");
  require(ev.failed&&ev.requests==ev.completed+ev.failed&&!ev.unsafe,"event terminal proof");
  std::cout<<"PASS wide compact P fault "<<mode<<" q="<<native_qindex()<<" cpu_key="<<cpu_key<<" reads="<<reads<<" private_I="<<sinks<<" P_batches="<<p_batches<<" failed_events="<<ev.failed<<" no_P_publication=1\n";
 }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}

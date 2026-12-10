#include "gav1/fused_numeric_launch.hpp"
#include "gav1/key_encoder.hpp"
#include "gav1/numeric_table_pack.hpp"
#include "hetero/cuda_driver.hpp"
#include <chrono>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
using namespace gav1;
namespace {
void need(bool x,const char* s){if(!x)throw std::runtime_error(s);}
void check(int rc,const char* s){if(rc)throw std::runtime_error(std::string(s)+":"+std::to_string(rc));}
constexpr uint64_t mib=1024*1024;
struct Owner {
 hetero::CudaDriver api;
 void *ctx{},*module{},*stream{},*event{};
 std::vector<uint64_t> device;
 std::vector<void*> pinned;
 uint64_t device_bytes{},pinned_bytes{};
 Owner(){device.reserve(64);pinned.reserve(8);}
 ~Owner(){close();}
 uint64_t alloc(uint64_t n){
  need(n&&n<=128*mib-device_bytes,"diagnostic device budget");
  uint64_t p{};check(api.alloc(&p,n),"alloc");device.push_back(p);device_bytes+=n;return p;
 }
 void* pin(uint64_t n){
  need(n&&n<=8*mib-pinned_bytes,"diagnostic pinned budget");
  void* p{};check(api.pin(&p,n,0),"pin");pinned.push_back(p);pinned_bytes+=n;return p;
 }
 bool close()noexcept{
  if(!ctx)return true;
  bool ok=api.ctx_sync()==0;
  if(ok){
   for(auto p:device)ok=(api.free(p)==0)&&ok;
   for(auto p:pinned)ok=(api.unpin(p)==0)&&ok;
   if(event)ok=(api.event_destroy(event)==0)&&ok;
   if(stream)ok=(api.stream_destroy(stream)==0)&&ok;
   if(module)ok=(api.unload(module)==0)&&ok;
  }
  ok=(api.ctx_destroy(ctx)==0)&&ok;ctx=nullptr;return ok;
 }
 void* fn(const char* name,unsigned threads){
  void* f{};check(api.function(&f,module,name),"function");
  int maximum=0,shared=0;check(api.fn_attr(&maximum,0,f),"threads");check(api.fn_attr(&shared,1,f),"shared");
  need(maximum>=int(threads)&&shared>=0&&shared<=49152,"kernel resources");return f;
 }
 void launch(void* f,unsigned blocks,unsigned threads,void** a){check(api.launch(f,blocks,1,1,threads,1,1,0,stream,a,nullptr),"baseline launch");}
};
struct Region {uint32_t origin,stride,n,id;};
static_assert(sizeof(Region)==16);
struct Input {
 FusedNumericJob job;
 std::vector<uint32_t> offsets;
 std::vector<uint8_t> baseline;
};
}
int main(int argc,char** argv){
 try{
  need(argc==7,"usage cubin raw-yuv420 width height jobs intra|reference|parallel");
  const unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]),nj=std::stoul(argv[5]);
  need((w==640&&h==384)||(w==1920&&h==1080),"geometry");need(nj>=2&&nj<=4,"jobs");
  const std::string mode=argv[6];need(mode=="intra"||mode=="reference"||mode=="parallel","mode");
  const bool intra=mode=="intra";const auto kind=intra?FusedNumericKind::intra:mode=="reference"?FusedNumericKind::inter_reference:FusedNumericKind::inter_parallel;
  const uint64_t luma=uint64_t(w)*h,frame=luma*3/2,pair=2*frame;
  const auto file_bytes=std::filesystem::file_size(argv[2]);need(file_bytes>=nj*pair&&file_bytes%pair==0,"source extent");
  std::ifstream source(argv[2],std::ios::binary);need(bool(source),"source open");
  std::ifstream cubin(argv[1],std::ios::binary|std::ios::ate);auto size=cubin.tellg();need(bool(cubin)&&size>0&&size<32*std::streamoff(mib),"cubin extent");
  std::vector<char> image(static_cast<size_t>(size));cubin.seekg(0);cubin.read(image.data(),size);need(bool(cubin),"cubin read");
  Owner o;check(o.api.init(0),"init");int dev=0,major=0,minor=0;
  check(o.api.dev(&dev,0),"device");check(o.api.attr(&major,75,dev),"major");check(o.api.attr(&minor,76,dev),"minor");need(major==7&&minor==0,"SM70");
  check(o.api.ctx_create(&o.ctx,0,dev),"context");
  int(*meminfo)(size_t*,size_t*){};o.api.bind(meminfo,"cuMemGetInfo_v2");size_t available=0,total=0;
  check(meminfo(&available,&total),"headroom");need(total>=available&&available>=128*mib+1024*mib,"memory headroom");
  check(o.api.load(&o.module,image.data()),"module");check(o.api.stream_create(&o.stream,1),"stream");check(o.api.event_create(&o.event,2),"event");
  auto tab=native_numeric_tables();auto pack=pack_numeric_tables(tab.levels,tab.bases,tab.norms);
  const auto td=o.alloc(pack.bytes.size());check(o.api.upload(td,pack.bytes.data(),pack.bytes.size()),"tables");
  FusedNumericTables tables{td+pack.table,td+pack.basis,td+pack.norm};
  auto old_intra=o.fn("intra_anchor_analysis_sm70",128);
  auto old_prepare=o.fn(mode=="parallel"?"prepare_regions_parallel_sm70":"prepare_regions_sm70",128);
  auto old_inverse=o.fn("chain_inverse",64),old_publish=o.fn("chain_publish",128),old_pack=o.fn("chain_rd_pack",128);
  FusedNumericFunctions fn{o.fn("fused_intra_anchor_analysis_sm70",128),o.fn("fused_prepare_regions_sm70",128),o.fn("fused_prepare_regions_parallel_sm70",128),o.fn("fused_chain_inverse",64),o.fn("fused_chain_publish",128),o.fn("fused_chain_rd_pack",128)};
  std::vector<Input> input(nj);std::vector<FusedNumericJob> jobs;
  std::vector<uint8_t> pixels(luma);
  auto upload_plane=[&](uint64_t offset){
   source.seekg(static_cast<std::streamoff>(offset));need(bool(source),"seek");source.read(reinterpret_cast<char*>(pixels.data()),pixels.size());need(size_t(source.gcount())==pixels.size(),"read luma");
   auto p=o.alloc(luma);check(o.api.upload(p,pixels.data(),pixels.size()),"upload luma");return p;
  };
  unsigned total_regions=0;uint64_t max_output=0;
  for(unsigned k=0;k<nj;++k){
   auto& x=input[k];auto& j=x.job;
   j.source=upload_plane(k*pair+(intra?0:frame));j.source_bytes=luma;
   if(!intra){j.reference=upload_plane(k*pair);j.reference_bytes=luma;}
   j.count=20+13*k;total_regions+=j.count;
   std::vector<Region> regions;uint32_t offset=0;
   for(unsigned i=0;i<j.count;++i){
    const unsigned n=16u<<(i%3),rx=(i*7+k*3)%(w/n),ry=(i*11+k)%(h/n);
    regions.push_back({ry*n*w+rx*n,w,n,i});x.offsets.push_back(offset);offset+=intra?324:116+4*n*n;
   }
   std::vector<uint8_t> wire(j.count*20);std::memcpy(wire.data(),regions.data(),j.count*16);std::memcpy(wire.data()+j.count*16,x.offsets.data(),j.count*4);
   j.regions=o.alloc(wire.size());check(o.api.upload(j.regions,wire.data(),wire.size()),"descriptors");
   if(!intra){j.anchors=o.alloc(uint64_t(j.count)*4172);j.recon=o.alloc(uint64_t(j.count)*2*4104);j.meta=o.alloc(uint64_t(j.count)*32);j.summary=o.alloc(uint64_t(j.count)*116);}
   const uint64_t bytes=uint64_t(j.count)*(intra?324:116+4*4096);
   j.output=o.alloc(bytes);x.baseline.resize(bytes);max_output=std::max(max_output,bytes);jobs.push_back(j);
  }
  auto* download=static_cast<uint8_t*>(o.pin(max_output));
  auto readback=[&](const Input& x){
   check(o.api.d2h(download,x.job.output,x.baseline.size(),o.stream),"readback");check(o.api.ctx_sync(),"readback proof");
  };
  auto levels=tables.levels,bases=tables.bases,norms=tables.norms;
  for(auto& x:input){
   auto j=x.job;check(o.api.memset(j.output,0,x.baseline.size(),o.stream),"baseline clear");
   if(intra){void* a[]{&j.source,&j.regions,&bases,&norms,&j.output,&j.count};o.launch(old_intra,j.count,128,a);}
   else{
    void* a[]{&j.source,&j.reference,&j.regions,&levels,&bases,&norms,&j.anchors,&j.count};o.launch(old_prepare,j.count,128,a);
    void* b[]{&j.source,&j.reference,&j.regions,&j.anchors,&j.recon,&j.meta,&j.count};o.launch(old_inverse,2*j.count,64,b);
    void* c[]{&j.source,&j.reference,&j.regions,&j.anchors,&j.meta,&j.summary,&j.count};o.launch(old_publish,j.count,128,c);
    void* d[]{&j.reference,&j.regions,&j.anchors,&j.recon,&j.summary,&j.output,&j.count};o.launch(old_pack,j.count,128,d);
   }
   readback(x);std::memcpy(x.baseline.data(),download,x.baseline.size());
   for(unsigned i=0;i<j.count;++i){int id=0,status=0;std::memcpy(&id,x.baseline.data()+x.offsets[i],4);std::memcpy(&status,x.baseline.data()+x.offsets[i]+4,4);need(id==int(i)&&status==0,"baseline result identity/status");}
  }
  const uint64_t jb=nj*sizeof(FusedNumericJob),bb=total_regions*sizeof(FusedNumericBlock);
  auto* pj=static_cast<FusedNumericJob*>(o.pin(jb));auto* pb=static_cast<FusedNumericBlock*>(o.pin(bb));
  FusedNumericWire wire{{pj,nj},{pb,total_regions},o.alloc(jb),o.alloc(bb),jb,bb};
  auto receipt=enqueue_fused_numeric(o.api,kind,jobs,fn,tables,wire,o.stream,o.event);
  check(o.api.ctx_sync(),"fused completion");check(o.api.query(o.event),"fused event");
  for(const auto& x:input){readback(x);need(std::memcmp(download,x.baseline.data(),x.baseline.size())==0,"fused output mismatch");}
  need(receipt.jobs==nj&&receipt.regions==total_regions&&receipt.kernel_launches==(intra?1u:4u),"receipt");
  const auto db=o.device_bytes,pb_bytes=o.pinned_bytes;need(o.close(),"resource release");
  std::cout<<"FUSED_NUMERIC_REAL "<<mode<<" jobs="<<nj<<" regions="<<total_regions<<" baseline_launches="<<nj*(intra?1u:4u)<<" fused_launches="<<receipt.kernel_launches<<" descriptor_bytes="<<receipt.descriptor_bytes<<" device_bytes="<<db<<" pinned_bytes="<<pb_bytes<<" exact_output=1 cleanup=1\n";
  return 0;
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}

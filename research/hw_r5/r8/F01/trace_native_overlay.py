"""Create a trace-only source mirror of the exact selected native codec.
No production source change; all inserted hooks only observe execution.
"""
import hashlib,pathlib,sys,shutil
src=pathlib.Path(sys.argv[1]);dst=pathlib.Path(sys.argv[2])
assert not dst.exists()
shutil.copytree(src,dst,symlinks=True)
def edit(path,digest,pairs):
 p=dst/path; raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==digest,path
 s=raw.decode()
 for a,b in pairs:
  assert s.count(a)==1,(path,a,s.count(a));s=s.replace(a,b,1)
 p.write_text(s)
header=r'''#pragma once
#include <chrono>
#include <atomic>
#include <iostream>
#include <syncstream>
namespace gav1::r8trace {
inline thread_local unsigned gop=0,frame=0,window=0;
inline thread_local uint64_t last_request=0;
inline std::atomic<uint64_t> sequence{0};
inline uint64_t now(){return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();}
inline uint64_t request(unsigned n){
 const auto id=++sequence;last_request=id;std::osyncstream(std::cerr)<<"TRACE_REQ "<<id<<" "<<gop<<" "<<frame<<" "<<window<<" "<<n<<"\n";return id;
}
inline void body(uint64_t task,unsigned stage,unsigned commit,uint64_t a,uint64_t b){
 std::osyncstream(std::cerr)<<"TRACE_CPU "<<gop<<" "<<frame<<" "<<window<<" "<<task<<" "<<stage<<" "<<commit<<" "<<a<<" "<<b<<"\n";
}
}
'''
(dst/"native/include/gav1/r8_trace_only.hpp").write_text(header)
edit("native/modules/codec-av1/integration/r7_cli/main.cpp","679df931ebe3e5efaeda3b5ab802c83adee513bf641540836b16beb81e0e4d04",[
("    const size_t n=size_t(w)*h*3/2;\n    std::ifstream source(input,std::ios::binary);","    gav1::r8trace::gop=first;\n    const size_t n=size_t(w)*h*3/2;\n    std::ifstream source(input,std::ios::binary);")])
edit("native/apps/r8_cli/continuous_reference.hpp","0e2934d826e8d5fe243e7e96b8a9f209e3c96bf865e8c7cd4194e212025196ab",[
('#include "gav1/key_encoder.hpp"','#include "gav1/key_encoder.hpp"\n#include "gav1/r8_trace_only.hpp"'),
("        auto raw=read(i);","        r8trace::frame=i; r8trace::window=0;\n        auto raw=read(i);"),
("            ++r.windows;","            ++r.windows; ++r8trace::window;\n            std::osyncstream(std::cerr)<<\"TRACE_WINDOW \"<<r8trace::gop<<\" \"<<i<<\" \"<<r8trace::window<<\" \"<<f.tasks.size()<<\" \"<<f.bindings.size()<<\"\\n\";"),
("                imported=i>0;","                imported=i>0;\n                std::osyncstream(std::cerr)<<\"TRACE_REF \"<<r8trace::gop<<\" \"<<i<<\" \"<<refs<<\" \"<<extent<<\"\\n\";"),
("        reference=std::move(out.visible_recon);++r.frames;","        reference=std::move(out.visible_recon);++r.frames;\n        std::osyncstream(std::cerr)<<\"TRACE_FRAME \"<<r8trace::gop<<\" \"<<i<<\" \"<<r.commits-before<<\" \"<<out.sb<<\"\\n\";")])
edit("native/apps/r8_cli/continuous_numeric.hpp","fd0146544607563146e097f9e4fa630e07e4c9ac7f9ede77b2b2dad0c21b1359",[
("                    if(!f.numeric_group||t.stage!=InterStage::numeric)t.run();\n                    if(t.commit)t.commit();",
"""                    if(!f.numeric_group||t.stage!=InterStage::numeric){auto a=r8trace::now();t.run();auto b=r8trace::now();r8trace::body(t.id,unsigned(t.stage),0,a,b);}
                    if(t.commit){auto a=r8trace::now();t.commit();auto b=r8trace::now();r8trace::body(t.id,unsigned(t.stage),1,a,b);}""")])
gpu=r'''// Timing events bracket actual launches on the same CUDA stream. A single
// device origin is bracketed by host monotonic times before any submission.
struct TraceGpu {
 CudaDriver& api; void* origin{}; uint64_t lo{},hi{}; std::mutex m;
 struct Row {void* a{};void* b{};uint64_t group{};unsigned ordinal{};};
 std::vector<Row> rows; uint64_t omitted{};
 explicit TraceGpu(CudaDriver& a,void* stream):api(a){
  check(api.event_create(&origin,0),"trace origin");
  lo=r8trace::now();check(api.record(origin,stream),"trace record");check(api.ctx_sync(),"trace anchor");hi=r8trace::now();
  std::osyncstream(std::cerr)<<"TRACE_ANCHOR "<<lo<<" "<<hi<<"\n";
 }
 int launch(uint64_t group,unsigned ord,void* f,unsigned x,unsigned y,unsigned z,unsigned bx,unsigned by,unsigned bz,unsigned sh,void* stream,void** args,void** extra){
  Row r{};r.group=group;r.ordinal=ord;
  {std::lock_guard l(m);if(rows.size()>=4096){++omitted;return api.launch(f,x,y,z,bx,by,bz,sh,stream,args,extra);}
   check(api.event_create(&r.a,0),"trace start event");check(api.event_create(&r.b,0),"trace end event");rows.push_back(r);}
  check(api.record(r.a,stream),"trace start");auto rc=api.launch(f,x,y,z,bx,by,bz,sh,stream,args,extra);
  check(api.record(r.b,stream),"trace end");return rc;
 }
 bool finish() noexcept{
  bool ok=true;
  for(auto r:rows){float a=0,b=0;auto x=api.elapsed(&a,origin,r.a),y=api.elapsed(&b,origin,r.b);
   if(x||y||a<0||b<a)ok=false;
   else std::osyncstream(std::cerr)<<"TRACE_GPU "<<r.group<<" "<<r.ordinal<<" "<<uint64_t(double(a)*1e6)<<" "<<uint64_t(double(b)*1e6)<<"\n";
   ok=(api.event_destroy(r.a)==0)&&ok;ok=(api.event_destroy(r.b)==0)&&ok;
  }
  std::osyncstream(std::cerr)<<"TRACE_GPU_TOTAL "<<rows.size()<<" "<<omitted<<"\n";
  return (api.event_destroy(origin)==0)&&ok;
 }
};
struct TraceDriver {
 CudaDriver& api;TraceGpu& trace;uint64_t group;unsigned ordinal{};
 int h2d(uint64_t d,const void* s,size_t n,void* stream){return api.h2d(d,s,n,stream);}
 int memset(uint64_t d,unsigned char c,size_t n,void* stream){return api.memset(d,c,n,stream);}
 int record(void* e,void* stream){return api.record(e,stream);}
 int launch(void* f,unsigned x,unsigned y,unsigned z,unsigned bx,unsigned by,unsigned bz,unsigned sh,void* stream,void** args,void** extra){
  return trace.launch(group,++ordinal,f,x,y,z,bx,by,bz,sh,stream,args,extra);
 }
};
'''
edit("native/modules/codec-av1/physical/src/resident_numeric.cpp","eff3ed45290eaf89b46da9f14609784b3e0e91a63fe83525f49fe1422d93dd9d",[
('#include "gav1/resident_numeric.hpp"','#include "gav1/resident_numeric.hpp"\n#include "gav1/r8_trace_only.hpp"'),
("struct FusedRequest {FusedNumericJob job;bool fault{};};",gpu+"\nstruct FusedRequest {FusedNumericJob job;bool fault{};uint64_t trace_id{};};"),
(" std::vector<GroupSlot> group_slots;"," std::vector<GroupSlot> group_slots;\n std::unique_ptr<TraceGpu> trace_gpu;"),
("     event_queue=std::make_unique<NumericEventQueue>","     trace_gpu=std::make_unique<TraceGpu>(api,group_slots.at(0).stream);\n     event_queue=std::make_unique<NumericEventQueue>"),
("  const auto receipt=enqueue_fused_numeric(api,kind,jobs,fused_fn,tables,slot.wire,slot.stream,slot.event,limit*cap,compact_return);",
"""  auto group=++r8trace::sequence;
  {std::osyncstream line(std::cerr);line<<"TRACE_GROUP "<<group<<" "<<i<<" "<<unsigned(kind);for(auto& r:requests)line<<" "<<r.trace_id;line<<"\\n";}
  TraceDriver observed{api,*trace_gpu,group};
  const auto receipt=enqueue_fused_numeric(observed,kind,jobs,fused_fn,tables,slot.wire,slot.stream,slot.event,limit*cap,compact_return);"""),
("     ok=free_group_slots()&&ok;","     if(trace_gpu){ok=trace_gpu->finish()&&ok;trace_gpu.reset();}\n     ok=free_group_slots()&&ok;"),
("if(ctx.event_queue)group_ticket=ctx.event_queue->submit(kind,FusedRequest{job,fault},n);","if(ctx.event_queue)group_ticket=ctx.event_queue->submit(kind,FusedRequest{job,fault,r8trace::request(n)},n);"),
("   auto receipt=execute_generated_plan(result.registered.baseline,b,!async_mode,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier);","   r8trace::last_request=0;\n   auto receipt=execute_generated_plan(result.registered.baseline,b,!async_mode,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier);"),
("   ready=true;stat.peak_stage_pending=","   if(r8trace::last_request)std::osyncstream(std::cerr)<<\"TRACE_PLAN \"<<r8trace::last_request<<\" \"<<receipt.computes<<\" \"<<receipt.transfers<<\" \"<<receipt.proofs<<\" \"<<receipt.retired<<\" \"<<receipt.h2d<<\" \"<<receipt.d2h<<\" \"<<unsigned(b.upload)<<\" \"<<unsigned(borrowed_assets)<<\"\\n\";\n   ready=true;stat.peak_stage_pending=")])
print("TRACE_ONLY_MIRROR_READY")

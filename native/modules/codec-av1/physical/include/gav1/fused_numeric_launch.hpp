#pragma once
#include "fused_numeric_dispatch.hpp"
#include <cstring>
namespace gav1 {
struct FusedNumericFunctions {void* intra{},*prepare_reference{},*prepare_parallel{},*inverse{},*publish{},*pack{};};
struct FusedNumericTables {uint64_t levels{},bases{},norms{};};
struct FusedNumericWire {
 std::span<FusedNumericJob> pinned_jobs;std::span<FusedNumericBlock> pinned_blocks;
 uint64_t device_jobs{},device_blocks{},job_capacity{},block_capacity{};
};
struct FusedNumericSubmission {unsigned jobs{},regions{},kernel_launches{};uint64_t descriptor_bytes{};};
// Provider-side enqueue only. The caller supplies admitted, disjoint physical
// backing and an exclusive stream/event, and must retain all buffers until
// actual terminal event proof. On any error, synchronize before reclamation.
// No semantic commit, completion proof or resource admission is manufactured.
template<class Driver>
FusedNumericSubmission enqueue_fused_numeric(Driver& api,FusedNumericKind kind,
 std::span<const FusedNumericJob> jobs,const FusedNumericFunctions& fn,FusedNumericTables tables,
 const FusedNumericWire& wire,void* stream,void* event,unsigned max_regions=560,bool compact=false,unsigned qindex=208){
 const auto plan=make_fused_numeric_plan(kind,jobs,max_regions,compact);
 const auto n=static_cast<unsigned>(plan.blocks.size()),nj=static_cast<unsigned>(jobs.size());
 const uint64_t jb=uint64_t(nj)*sizeof(FusedNumericJob),bb=uint64_t(n)*sizeof(FusedNumericBlock);
 const bool intra=kind==FusedNumericKind::intra;
 auto prepare=kind==FusedNumericKind::inter_reference?fn.prepare_reference:fn.prepare_parallel;
 if(!stream||!event||!tables.bases||!tables.norms||(!intra&&!tables.levels)||
    (intra?!fn.intra:(!prepare||!fn.inverse||!fn.publish||!fn.pack))||
    wire.pinned_jobs.size()<nj||wire.pinned_blocks.size()<n||!wire.device_jobs||!wire.device_blocks||
    wire.device_jobs%8||wire.device_blocks%4||wire.job_capacity<jb||wire.block_capacity<bb)
  throw std::invalid_argument("fused launch admission");
 auto check=[](int rc){if(rc)throw std::runtime_error("fused driver submission failed");};
 std::copy(plan.jobs.begin(),plan.jobs.end(),wire.pinned_jobs.begin());
 std::copy(plan.blocks.begin(),plan.blocks.end(),wire.pinned_blocks.begin());
 auto dj=wire.device_jobs,db=wire.device_blocks;auto levels=tables.levels,bases=tables.bases,norms=tables.norms;
 unsigned count=n;
 check(api.h2d(dj,wire.pinned_jobs.data(),jb,stream));check(api.h2d(db,wire.pinned_blocks.data(),bb,stream));
 for(const auto& x:jobs)check(api.memset(x.output,0,(compact&&!intra?x.reserved:uint64_t(x.count)*(intra?324:116+4*4096)),stream));
 unsigned launches=0;
 auto launch=[&](void* f,unsigned blocks,unsigned threads,void** args){check(api.launch(f,blocks,1,1,threads,1,1,0,stream,args,nullptr));++launches;};
 if(intra){void* args[]{&dj,&db,&bases,&norms,&count};launch(fn.intra,n,128,args);}
 else{
  void* p[]{&dj,&db,&levels,&bases,&norms,&count};launch(prepare,n,128,p);
  void* args[]{&dj,&db,&count};if(qindex==208)launch(fn.inverse,2*n,64,args);else{void* qargs[]{&dj,&db,&count,&qindex};launch(fn.inverse,2*n,64,qargs);}launch(fn.publish,n,128,args);launch(fn.pack,n,128,args);
 }
 check(api.record(event,stream));return {nj,n,launches,jb+bb};
}
}

#include "hetero/hardware_profile.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace { unsigned checks=0; void check(bool x,const char* why){++checks;if(!x)throw std::runtime_error(why);} }
int main(){
    HostSnapshot host{};host.generation=7;host.lanes={{0,0,0},{1,0,1}};
    host.available_bytes=1024*1024;host.memory_available_known=true;host.avx2=true;
    ResourceProfile a{};a.snapshot=7;a.cpu_ids={0,1};a.avx2=true;a.physical_cores=2;
    a.admitted[Resource::cpu_lanes]=2;a.admitted[Resource::host_bytes]=65536;
    a.admitted[Resource::pinned_bytes]=4096;a.admitted[Resource::device_bytes]=65536;
    a.admitted[Resource::scratch_bytes]=4096;a.admitted[Resource::task_slots]=4;
    a.admitted[Resource::event_slots]=4;a.gpu_admitted=true;
    CudaDescription cuda{};cuda.architecture=ComputeCapability{7,0};cuda.multiprocessors=80;
    cuda.warp_size=32;cuda.streams=true;cuda.events=true;
    std::array<HardwareStorage,3> storage{{{1,Location::host,65536,64},{2,Location::device,65536,256},{3,Location::pinned,4096,64}}};
    std::array<HardwareDevice,4> devices{{{1,1,DeviceKind::cpu,true,2,{}},{2,2,DeviceKind::cuda,true,{},cuda},{3,0,DeviceKind::dma,true,{},{}},{4,0,DeviceKind::io,false,{},{}}}};
    std::array<HardwareLink,1> links{{{1,3,2,3,16,16}}};
    HardwareProfileView p{10,host,a,devices,storage,links};
    Credits c{};c[Resource::cpu_lanes]=1;c[Resource::task_slots]=1;c[Resource::event_slots]=1;
    SemanticTask t{1,9,0,0,{},{},16};
    Capability cpu{9,1,7,1,DeviceKind::cpu,1,32,false,true,false,c};
    auto gpu=cpu;gpu.device=2;gpu.kind=DeviceKind::cuda;gpu.implementation=2;
    gpu.resources[Resource::cpu_lanes]=0;gpu.resources[Resource::device_bytes]=4096;
    VariantRequirements gr{CpuIsa::scalar,ComputeCapability{7,0},true,true};
    check(valid_hardware_profile(p),"valid discovery");
    check(profile_eligible(p,t,cpu),"CPU");
    check(profile_eligible(p,t,cpu,{CpuIsa::avx2,{}}),"AVX2");
    check(!profile_eligible(p,t,cpu,{CpuIsa::avx512f,{}}),"unavailable ISA");
    check(profile_eligible(p,t,gpu,gr),"CUDA");
    gr.minimum_cuda=ComputeCapability{8,0};check(!profile_eligible(p,t,gpu,gr),"unsupported arch");
    gr.minimum_cuda=ComputeCapability{7,0};
    a.gpu_admitted=false;check(!profile_eligible(p,t,gpu,gr),"discovery not admission");
    check(!profile_transfer_eligible(p,1,256),"DMA without admission");
    a.gpu_admitted=true;check(profile_transfer_eligible(p,1,256),"DMA");
    check(!profile_transfer_eligible(p,1,17),"DMA granularity");
    check(!profile_transfer_eligible(p,1,8192),"DMA capacity");
    check(!profile_transfer_eligible(p,2,256),"missing link");
    devices[1].cuda->events.reset();check(!profile_eligible(p,t,gpu,gr),"unknown events");
    devices[1].cuda->events=true;devices[1].provider_registered=false;
    check(!profile_eligible(p,t,gpu,gr),"missing provider");
    devices[1].provider_registered=true;
    auto io=cpu;io.device=4;io.kind=DeviceKind::io;check(!profile_eligible(p,t,io),"reserved IO");
    devices[3].provider_registered=true;check(!valid_hardware_profile(p),"IO cannot register");
    devices[3].provider_registered=false;
    auto wrong=gpu;wrong.kind=DeviceKind::cpu;check(!profile_eligible(p,t,wrong),"device-kind mismatch");
    a.cpu_ids={0,0};check(!valid_hardware_profile(p),"duplicate affinity");
    a.cpu_ids={0,1};a.snapshot=8;check(!valid_hardware_profile(p),"stale snapshot");
    a.snapshot=7;a.admitted[Resource::host_bytes]=2*1024*1024;check(!valid_hardware_profile(p),"discovery ceiling");
    a.admitted[Resource::host_bytes]=65536;
    auto excessive=cpu;excessive.resources[Resource::cpu_lanes]=3;check(!profile_eligible(p,t,excessive),"credits");
    storage[2].id=1;check(!valid_hardware_profile(p),"duplicate storage");storage[2].id=3;
    links[0].engine=1;check(!valid_hardware_profile(p),"wrong link engine");links[0].engine=3;
    CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=10;k.toolchain=11;k.driver=12;
    k.provider=13;k.implementation=2;k.equivalence=7;k.operation=9;k.device=2;k.shape=14;
    k.precision=15;k.layout=16;k.residency=17;k.pressure=18;k.protocol=19;
    k.work_units=16;k.batch=8;k.workers=0;k.slots=2;k.link=0;k.bytes=0;
    MeasuredCostEvidence e{k,100,101,50000,4,200};
    check(match_measured_evidence(k,e)==EvidenceMatch::exact_scope,"exact scope");
    auto other=k;other.pressure=20;check(match_measured_evidence(other,e)==EvidenceMatch::incompatible,"contention");
    other=k;other.residency=20;check(match_measured_evidence(other,e)==EvidenceMatch::incompatible,"residency");
    other=k;other.batch=24;check(match_measured_evidence(other,e)==EvidenceMatch::incompatible,"batch");
    other=k;other.driver=20;check(match_measured_evidence(other,e)==EvidenceMatch::incompatible,"driver");
    other=k;other.slots.reset();check(match_measured_evidence(other,e)==EvidenceMatch::unavailable,"unknown scope");
    e.duration_ns=0;check(match_measured_evidence(k,e)==EvidenceMatch::unavailable,"zero measured cost");
    e.duration_ns=50000;e.uncertainty_ns.reset();
    check(match_measured_evidence(k,e)==EvidenceMatch::exact_scope&&!e.uncertainty_ns,"uncertainty explicit");
    other=k;other.subject=CostSubject::transfer;check(!other.complete(),"unknown transfer extent");
    other.link=1;other.bytes=256;check(other.complete(),"transfer scope");
    // The actual discovered/admitted CPU profile also consumes original host
    // authority, without inventing GPU or transfer capability.
    auto real=discover_host(50);HostPolicy hp{};hp.reserve_bytes=8*1024ULL*1024*1024;
    hp.ceilings[Resource::host_bytes]=1024*1024;hp.ceilings[Resource::cpu_lanes]=1;
    hp.ceilings[Resource::task_slots]=2;hp.ceilings[Resource::event_slots]=2;
    auto admitted=admit_host(real,hp);
    std::array<HardwareStorage,1> hs{{{1,Location::host,{},64}}};
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,1,{}}}};
    HardwareProfileView live{99,real,admitted,hd,hs,{}};
    check(valid_hardware_profile(live),"actual host profile");
    check(profile_eligible(live,t,cpu),"actual host admitted CPU");
    check(!profile_eligible(live,t,gpu,gr),"no invented CUDA support");
    std::cout<<"hardware profile contract: "<<checks<<" checks passed\n";
}

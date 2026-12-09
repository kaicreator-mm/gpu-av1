#include "fused_numeric_launch.hpp"
#include <iostream>
using namespace gav1;
void need(bool b){if(!b)throw std::runtime_error("contract");}
struct Mock {
 unsigned uploads{},clears{},events{},launches{},fail_at{};std::vector<unsigned> grid,threads;std::vector<void*> functions;
 int h2d(uint64_t,const void*,size_t,void*){++uploads;return 0;}
 int memset(uint64_t,unsigned char,size_t,void*){++clears;return 0;}
 int launch(void* f,unsigned x,unsigned,unsigned,unsigned t,unsigned,unsigned,unsigned,void*,void**,void**){functions.push_back(f);grid.push_back(x);threads.push_back(t);++launches;return launches==fail_at?1:0;}
 int record(void*,void*){++events;return 0;}
};
int main(){
 int handles[8]{};FusedNumericFunctions f{handles,handles+1,handles+2,handles+3,handles+4,handles+5};
 std::array<FusedNumericJob,2> jobs{};
 for(unsigned i=0;i<2;++i){auto& j=jobs[i];uint64_t b=0x10000000ULL+i*0x1000000ULL;j.source=b;j.source_bytes=0x10000;j.regions=b+0x100000;j.output=b+0xa00000;j.count=10+i;}
 std::array<FusedNumericJob,2> pinned_jobs{};std::array<FusedNumericBlock,32> pinned_blocks{};
 FusedNumericWire w{pinned_jobs,pinned_blocks,0x80000000,0x81000000,sizeof(pinned_jobs),sizeof(pinned_blocks)};
 FusedNumericTables tables{0x90000000,0x91000000,0x92000000};
 Mock a;auto r=enqueue_fused_numeric(a,FusedNumericKind::intra,jobs,f,tables,w,handles+6,handles+7);
 need(r.jobs==2&&r.regions==21&&r.kernel_launches==1&&r.descriptor_bytes==2*88+21*8&&a.uploads==2&&a.clears==2&&a.events==1&&a.grid==std::vector<unsigned>{21}&&a.functions[0]==f.intra);
 for(unsigned i=0;i<2;++i){auto& j=jobs[i];uint64_t b=j.source;j.reference=b+0x200000;j.reference_bytes=j.source_bytes;j.anchors=b+0x300000;j.recon=b+0x400000;j.meta=b+0x600000;j.summary=b+0x700000;}
 for(auto kind:{FusedNumericKind::inter_reference,FusedNumericKind::inter_parallel}){Mock m;auto z=enqueue_fused_numeric(m,kind,jobs,f,tables,w,handles+6,handles+7);need(z.kernel_launches==4&&m.uploads==2&&m.clears==2&&m.events==1&&m.grid==std::vector<unsigned>{21,42,21,21}&&m.threads==std::vector<unsigned>{128,64,128,128}&&m.functions[0]==(kind==FusedNumericKind::inter_reference?f.prepare_reference:f.prepare_parallel));}
 Mock bad;bad.fail_at=2;bool rejected=false;try{enqueue_fused_numeric(bad,FusedNumericKind::inter_reference,jobs,f,tables,w,handles+6,handles+7);}catch(const std::runtime_error&){rejected=true;}need(rejected&&bad.launches==2&&bad.events==0);
 Mock no;w.block_capacity=1;rejected=false;try{enqueue_fused_numeric(no,FusedNumericKind::inter_reference,jobs,f,tables,w,handles+6,handles+7);}catch(const std::invalid_argument&){rejected=true;}need(rejected&&!no.uploads&&!no.launches);
 std::cout<<"intra 1 launch; inter 4 launches for 2 jobs; 2 negative submission cases PASS (mock driver)\n";
}

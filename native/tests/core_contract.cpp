#include "gav1/core.hpp"
#include "gav1/context.h"
#include <stdexcept>
#include <array>
#include <cstdio>
using namespace gav1;
#define CHECK(x) do{if(!(x)){std::fprintf(stderr,"failure %d\n",__LINE__);return 1;}}while(0)
template<class F> bool rejected(F f){try{f();return false;}catch(const std::logic_error&){return true;}}
int main(){
    auto frame=[](uint64_t e,uint8_t pixel){
        std::vector<uint8_t> bytes(640*384*3/2,pixel);gav1_frame* f=nullptr;
        if(gav1_frame_create(640,384,e,bytes.data(),bytes.size(),&f)!=GAV1_OK)throw std::logic_error("frame create");
        return FrameOwner(f);
    };
    FramePair pair;CHECK(rejected([&]{pair.begin(frame(1,1));}));
    pair.begin(frame(0,12));CHECK(pair.source().epoch==0&&!pair.has_reference());
    CHECK(rejected([&]{pair.publish(frame(0,14));})&&rejected([&]{pair.reset();}));
    pair.retire_reads();CHECK(rejected([&]{pair.source();})&&rejected([&]{pair.publish(frame(1,14));}));
    pair.publish(frame(0,14));CHECK(pair.has_reference()&&!pair.active());
    pair.begin(frame(1,16));CHECK(pair.reference().epoch==0&&pair.reference().plane[0][0]==14);
    pair.retire_reads();pair.publish(frame(1,18));pair.reset();CHECK(!pair.has_reference());
    CHECK(rejected([]{CandidateArena a(2,1);}));
    CandidateArena a(1,16384);
    TaskId t{};t.frame=1;t.reference=0;t.source={1,1,0};t.prediction={0,1,1};t.variant=t.policy=1;t.leaf_size=64;t.tx_size=32;t.qindex=208;t.zero=1;
    auto c=t;c.sb=1;c.ordinal=3;std::array consumers{t,c};
    auto h=a.reserve(t,consumers);
    CandidateArena other(1,16384);auto foreign=other.reserve(t,consumers);
    CHECK(rejected([&]{a.begin(foreign);})&&rejected([&]{a.finish();}));
    other.begin(foreign);NumericResult rr{};rr.coeff.tx_size=32;rr.pixels=1024;other.publish(foreign,rr);other.acquire(foreign,t);other.complete(foreign,t);other.acquire(foreign,c);other.complete(foreign,c);other.release(foreign);other.finish();
    CHECK(rejected([&]{a.reserve(t,consumers);}));
    CHECK(rejected([&]{a.acquire(h,c);}));
    a.begin(h);CHECK(rejected([&]{a.begin(h);}));
    NumericResult r{};r.coeff.tx_size=32;r.pixels=1024;r.sse=13;
    a.publish(h,r);
    CHECK(a.acquire(h,c).sse==13);
    CHECK(rejected([&]{a.release(h);}));
    a.complete(h,c);
    CHECK(a.acquire(h,t).pixels==1024);
    a.complete(h,t);a.release(h);CHECK(a.live()==0);
    auto h2=a.reserve(t,consumers);CHECK(h2.generation!=h.generation&&rejected([&]{a.begin(h);}));
    auto bad=c;bad.qindex=209;std::array wrong{bad};
    CHECK(rejected([&]{a.reserve(c,wrong);}));
    a.begin(h2);r.sse=UINT64_MAX;CHECK(rejected([&]{a.publish(h2,r);}));
    r.sse=0;a.publish(h2,r);a.acquire(h2,t);a.complete(h2,t);a.acquire(h2,c);a.complete(h2,c);a.release(h2);a.finish();
    gav1_context_grid *g=nullptr;CHECK(gav1_context_create(640,384,&g)==GAV1_OK);
    gav1_context_cell cells[4]{},got{};
    for(auto& cell:cells){cell.present=1;cell.partition_size=32;for(auto& v:cell.luma)v.size=16;}
    CHECK(gav1_context_commit_sb(g,1,cells)==GAV1_INVALID);
    cells[3].plane[0].dc_category=3;CHECK(gav1_context_commit_sb(g,0,cells)==GAV1_INVALID);
    CHECK(gav1_context_get(g,0,0,&got)==GAV1_OK&&!got.present);
    cells[3].plane[0].dc_category=2;CHECK(gav1_context_commit_sb(g,0,cells)==GAV1_OK);
    CHECK(gav1_context_get(g,1,1,&got)==GAV1_OK&&got.present&&got.plane[0].dc_category==2);
    CHECK(gav1_context_get(g,-1,0,&got)==GAV1_OK&&!got.present);
    CHECK(gav1_context_committed(g)==1);gav1_context_destroy(g);
    return 0;
}

#pragma once
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <algorithm>
#include <array>
#include <cstring>
#include <limits>
#include <memory>
#include <span>
#include <thread>
#include <vector>
namespace gav1::r5::motion {
struct Candidate {uint32_t sad;int32_t dx,dy;bool operator==(const Candidate&)const=default;};
static_assert(sizeof(Candidate)==12);
// First four ranked unique alternatives; fifth always explicit zero motion.
using Top=std::array<Candidate,5>;
static_assert(sizeof(Top)==60);
inline constexpr uint32_t invalid=UINT32_MAX;
inline constexpr char ptx[]=R"ptx(
.version 6.0
.target sm_70
.address_size 64
.visible .entry pyramid(.param .u64 input,.param .u64 output,.param .u32 width,.param .u32 height){
.reg .pred %p;
.reg .b32 %r<20>;
.reg .b64 %d<8>;
ld.param.u64 %d0,[input]; ld.param.u64 %d1,[output];
ld.param.u32 %r0,[width]; ld.param.u32 %r1,[height];
shr.u32 %r2,%r0,1; shr.u32 %r3,%r1,1;
mov.u32 %r4,%ctaid.x; mov.u32 %r5,%ntid.x; mov.u32 %r6,%tid.x;
mad.lo.u32 %r7,%r4,%r5,%r6;
mul.lo.u32 %r8,%r2,%r3; setp.ge.u32 %p,%r7,%r8; @%p bra PDONE;
div.u32 %r9,%r7,%r2; rem.u32 %r10,%r7,%r2;
shl.b32 %r9,%r9,1; shl.b32 %r10,%r10,1;
mad.lo.u32 %r11,%r9,%r0,%r10; cvt.u64.u32 %d2,%r11; add.u64 %d3,%d0,%d2;
cvt.u64.u32 %d4,%r0; add.u64 %d5,%d3,%d4;
ld.global.u8 %r12,[%d3]; ld.global.u8 %r13,[%d3+1];
ld.global.u8 %r14,[%d5]; ld.global.u8 %r15,[%d5+1];
add.u32 %r16,%r12,%r13; add.u32 %r17,%r14,%r15; add.u32 %r18,%r16,%r17; add.u32 %r18,%r18,2; shr.u32 %r18,%r18,2;
cvt.u64.u32 %d6,%r7; add.u64 %d7,%d1,%d6; st.global.u8 [%d7],%r18;
PDONE: ret;
}
.visible .entry coarse(.param .u64 src,.param .u64 ref,.param .u64 costs,.param .u64 winners,.param .u32 width,.param .u32 height){
.reg .pred %p<5>;
.reg .b32 %r<40>;
.reg .b64 %d<16>;
ld.param.u64 %d0,[src]; ld.param.u64 %d1,[ref]; ld.param.u64 %d2,[costs]; ld.param.u64 %d3,[winners];
ld.param.u32 %r0,[width]; ld.param.u32 %r1,[height];
mov.u32 %r2,%ctaid.x; mov.u32 %r3,%tid.x;
setp.ge.u32 %p0,%r3,289; @%p0 bra DONE;
div.u32 %r4,%r0,8; div.u32 %r5,%r2,%r4; rem.u32 %r6,%r2,%r4;
mul.lo.u32 %r5,%r5,8; mul.lo.u32 %r6,%r6,8;
div.u32 %r8,%r3,17; rem.u32 %r7,%r3,17; sub.s32 %r7,%r7,8; sub.s32 %r8,%r8,8;
mov.u32 %r11,0xffffffff;

add.s32 %r12,%r6,%r7; add.s32 %r13,%r5,%r8;
setp.lt.s32 %p0,%r12,0; @%p0 bra STORE; setp.lt.s32 %p0,%r13,0; @%p0 bra STORE;
add.u32 %r14,%r12,8; add.u32 %r15,%r13,8; setp.gt.u32 %p0,%r14,%r0; @%p0 bra STORE; setp.gt.u32 %p0,%r15,%r1; @%p0 bra STORE;
mov.u32 %r11,0; mov.u32 %r16,0;
ROW:
add.u32 %r17,%r5,%r16; add.u32 %r18,%r13,%r16;
mad.lo.u32 %r19,%r17,%r0,%r6; mad.lo.u32 %r20,%r18,%r0,%r12;
cvt.u64.u32 %d6,%r19; cvt.u64.u32 %d7,%r20; add.u64 %d8,%d0,%d6; add.u64 %d9,%d1,%d7;
mov.u32 %r21,0;
COL:
cvt.u64.u32 %d10,%r21; add.u64 %d11,%d8,%d10; add.u64 %d12,%d9,%d10;
ld.global.u8 %r22,[%d11]; ld.global.u8 %r23,[%d12]; sub.s32 %r24,%r22,%r23; abs.s32 %r24,%r24; add.u32 %r11,%r11,%r24;
add.u32 %r21,%r21,1; setp.lt.u32 %p0,%r21,8; @%p0 bra COL;
add.u32 %r16,%r16,1; setp.lt.u32 %p0,%r16,8; @%p0 bra ROW;
STORE:
mad.lo.u32 %r25,%r2,289,%r3; mul.wide.u32 %d13,%r25,12; add.u64 %d14,%d2,%d13;
st.global.u32 [%d14],%r11; st.global.u32 [%d14+4],%r7; st.global.u32 [%d14+8],%r8;
DONE: ret;
}
.visible .entry rank_coarse(.param .u64 costs,.param .u64 winners){
.reg .pred %p<6>;
.reg .b32 %r<28>;
.reg .b64 %d<10>;
ld.param.u64 %d0,[costs]; ld.param.u64 %d1,[winners];
mov.u32 %r0,%ctaid.x;
mul.wide.u32 %d2,%r0,3468; add.u64 %d3,%d0,%d2;
mul.wide.u32 %d4,%r0,12; add.u64 %d5,%d1,%d4;
mov.u32 %r1,0;
NEXT:
mov.u32 %r2,0xffffffff; mov.u32 %r3,0; mov.u32 %r4,0; mov.u32 %r5,0;
SCAN:
mul.wide.u32 %d6,%r5,12; add.u64 %d7,%d3,%d6;
ld.global.u32 %r6,[%d7]; ld.global.s32 %r7,[%d7+4]; ld.global.s32 %r8,[%d7+8];
setp.eq.u32 %p0,%r6,0xffffffff; @%p0 bra SKIP;

setp.lt.u32 %p0,%r6,%r2; @%p0 bra TAKE;
setp.ne.u32 %p0,%r6,%r2; @%p0 bra SKIP;
setp.lt.s32 %p0,%r8,%r4; @%p0 bra TAKE;
setp.ne.s32 %p0,%r8,%r4; @%p0 bra SKIP;
setp.ge.s32 %p0,%r7,%r3; @%p0 bra SKIP;
TAKE: mov.u32 %r2,%r6; mov.u32 %r3,%r7; mov.u32 %r4,%r8;
SKIP: add.u32 %r5,%r5,1; setp.lt.u32 %p0,%r5,289; @%p0 bra SCAN;
mul.wide.u32 %d6,%r1,12; add.u64 %d7,%d5,%d6; st.global.u32 [%d7],%r2; st.global.u32 [%d7+4],%r3; st.global.u32 [%d7+8],%r4;
add.u32 %r1,%r1,1; setp.lt.u32 %p0,%r1,1; @%p0 bra NEXT;
ret;
}
.visible .entry fine(.param .u64 src,.param .u64 ref,.param .u64 costs,.param .u64 winners,.param .u32 width,.param .u32 height){
.reg .pred %p<5>;
.reg .b32 %r<40>;
.reg .b64 %d<16>;
ld.param.u64 %d0,[src]; ld.param.u64 %d1,[ref]; ld.param.u64 %d2,[costs]; ld.param.u64 %d3,[winners];
ld.param.u32 %r0,[width]; ld.param.u32 %r1,[height];
mov.u32 %r2,%ctaid.x; mov.u32 %r3,%tid.x;
setp.ge.u32 %p0,%r3,26; @%p0 bra DONE;
div.u32 %r4,%r0,16; div.u32 %r5,%r2,%r4; rem.u32 %r6,%r2,%r4;
mul.lo.u32 %r5,%r5,16; mul.lo.u32 %r6,%r6,16;
mul.wide.u32 %d4,%r2,12; add.u64 %d5,%d3,%d4;
ld.global.s32 %r7,[%d5+4]; ld.global.s32 %r8,[%d5+8]; shl.b32 %r7,%r7,1; shl.b32 %r8,%r8,1;
div.u32 %r9,%r3,5; rem.u32 %r10,%r3,5; sub.s32 %r9,%r9,2; sub.s32 %r10,%r10,2; add.s32 %r7,%r7,%r10; add.s32 %r8,%r8,%r9;
setp.eq.u32 %p0,%r3,25; @%p0 mov.u32 %r7,0; @%p0 mov.u32 %r8,0;
mov.u32 %r11,0xffffffff;
setp.lt.s32 %p0,%r7,-16; @%p0 bra STORE; setp.gt.s32 %p0,%r7,16; @%p0 bra STORE;
setp.lt.s32 %p0,%r8,-16; @%p0 bra STORE; setp.gt.s32 %p0,%r8,16; @%p0 bra STORE;
add.s32 %r12,%r6,%r7; add.s32 %r13,%r5,%r8;
setp.lt.s32 %p0,%r12,0; @%p0 bra STORE; setp.lt.s32 %p0,%r13,0; @%p0 bra STORE;
add.u32 %r14,%r12,16; add.u32 %r15,%r13,16; setp.gt.u32 %p0,%r14,%r0; @%p0 bra STORE; setp.gt.u32 %p0,%r15,%r1; @%p0 bra STORE;
mov.u32 %r11,0; mov.u32 %r16,0;
ROW:
add.u32 %r17,%r5,%r16; add.u32 %r18,%r13,%r16;
mad.lo.u32 %r19,%r17,%r0,%r6; mad.lo.u32 %r20,%r18,%r0,%r12;
cvt.u64.u32 %d6,%r19; cvt.u64.u32 %d7,%r20; add.u64 %d8,%d0,%d6; add.u64 %d9,%d1,%d7;
mov.u32 %r21,0;
COL:
cvt.u64.u32 %d10,%r21; add.u64 %d11,%d8,%d10; add.u64 %d12,%d9,%d10;
ld.global.u8 %r22,[%d11]; ld.global.u8 %r23,[%d12]; sub.s32 %r24,%r22,%r23; abs.s32 %r24,%r24; add.u32 %r11,%r11,%r24;
add.u32 %r21,%r21,1; setp.lt.u32 %p0,%r21,16; @%p0 bra COL;
add.u32 %r16,%r16,1; setp.lt.u32 %p0,%r16,16; @%p0 bra ROW;
STORE:
mad.lo.u32 %r25,%r2,26,%r3; mul.wide.u32 %d13,%r25,12; add.u64 %d14,%d2,%d13;
st.global.u32 [%d14],%r11; st.global.u32 [%d14+4],%r7; st.global.u32 [%d14+8],%r8;
DONE: ret;
}
.visible .entry rank_fine(.param .u64 costs,.param .u64 winners){
.reg .pred %p<6>;
.reg .b32 %r<28>;
.reg .b64 %d<10>;
ld.param.u64 %d0,[costs]; ld.param.u64 %d1,[winners];
mov.u32 %r0,%ctaid.x;
mul.wide.u32 %d2,%r0,312; add.u64 %d3,%d0,%d2;
mul.wide.u32 %d4,%r0,60; add.u64 %d5,%d1,%d4;
mov.u32 %r1,0;
NEXT:
mov.u32 %r2,0xffffffff; mov.u32 %r3,0; mov.u32 %r4,0; mov.u32 %r5,0;
SCAN:
mul.wide.u32 %d6,%r5,12; add.u64 %d7,%d3,%d6;
ld.global.u32 %r6,[%d7]; ld.global.s32 %r7,[%d7+4]; ld.global.s32 %r8,[%d7+8];
setp.eq.u32 %p0,%r6,0xffffffff; @%p0 bra SKIP;
mov.u32 %r9,0;
PREV:
setp.ge.u32 %p0,%r9,%r1; @%p0 bra CMP;
mul.wide.u32 %d8,%r9,12; add.u64 %d9,%d5,%d8; ld.global.s32 %r10,[%d9+4]; ld.global.s32 %r11,[%d9+8];
setp.eq.s32 %p1,%r7,%r10; setp.eq.s32 %p2,%r8,%r11; and.pred %p3,%p1,%p2; @%p3 bra SKIP;
add.u32 %r9,%r9,1; bra PREV;
CMP:
setp.lt.u32 %p0,%r6,%r2; @%p0 bra TAKE;
setp.ne.u32 %p0,%r6,%r2; @%p0 bra SKIP;
setp.lt.s32 %p0,%r8,%r4; @%p0 bra TAKE;
setp.ne.s32 %p0,%r8,%r4; @%p0 bra SKIP;
setp.ge.s32 %p0,%r7,%r3; @%p0 bra SKIP;
TAKE: mov.u32 %r2,%r6; mov.u32 %r3,%r7; mov.u32 %r4,%r8;
SKIP: add.u32 %r5,%r5,1; setp.lt.u32 %p0,%r5,26; @%p0 bra SCAN;
mul.wide.u32 %d6,%r1,12; add.u64 %d7,%d5,%d6; st.global.u32 [%d7],%r2; st.global.u32 [%d7+4],%r3; st.global.u32 [%d7+8],%r4;
add.u32 %r1,%r1,1; setp.lt.u32 %p0,%r1,4; @%p0 bra NEXT;
// Candidate 25 is explicit zero, even if not ranked.
ld.global.u32 %r6,[%d3+300];
st.global.u32 [%d5+48],%r6; st.global.u32 [%d5+52],0; st.global.u32 [%d5+56],0;
ret;
}
)ptx";
class IntegerSearch {
    using V=void*;using D=uint64_t;
    struct State {
        hetero::CudaDriver a;V ctx{},mod{},stream{},event{},pyr{},coarse{},rankc{},fine{},rankf{},pin{};
        D src{},ref{},sp{},rp{},cc{},cw{},fc{},fw{};
        unsigned w{},h{},blocks{};size_t bytes{},outbytes{},device{},pinned{};bool busy{},terminal{},safe{};
        std::thread::id owner=std::this_thread::get_id();
        static void need(bool ok,const char* msg){if(!ok)throw std::logic_error(msg);}
        static void check(int rc,const char* msg){if(rc)throw std::runtime_error(std::string(msg)+":"+std::to_string(rc));}
        bool close()noexcept{
            if(owner!=std::this_thread::get_id())return false;
            if(terminal)return safe;
            terminal=true;if(!ctx){safe=true;return true;}
            bool ok=a.ctx_sync()==0;
            if(ok){auto pass=[&](int rc){if(rc)ok=false;};
                if(event)pass(a.event_destroy(event));
                if(stream)pass(a.stream_destroy(stream));
                for(D p:{src,ref,sp,rp,cc,cw,fc,fw})if(p)pass(a.free(p));
                if(pin)pass(a.unpin(pin));
                if(mod)pass(a.unload(mod));
            }
            safe=a.ctx_destroy(ctx)==0&&ok;ctx=nullptr;return safe;
        }
        ~State(){close();}
        void launch(V f,unsigned grid,unsigned threads,V* args){check(a.launch(f,grid,1,1,threads,1,1,0,stream,args,nullptr),"motion kernel");}
    };
    std::shared_ptr<State> s_;
public:
    IntegerSearch(const hetero::ResourceProfile& p,unsigned w,unsigned h){
        using hetero::Resource;
        State::need(p.snapshot&&p.gpu_admitted&&p.admitted.valid()&&w>=32&&h>=32&&w<=1920&&h<=1088&&w%16==0&&h%16==0,"motion admission geometry");
        size_t n=size_t(w)*h,b=n/256,ob=b*sizeof(Top);
        size_t device=2*n+n/2+b*(289*12+12+26*12+sizeof(Top)),pin=2*n+ob;
        State::need(device<=p.admitted[Resource::device_bytes]&&pin<=p.admitted[Resource::pinned_bytes]&&p.admitted[Resource::task_slots]&&p.admitted[Resource::event_slots],"motion allocation bound");
        auto s=std::make_shared<State>();s->w=w;s->h=h;s->blocks=b;s->bytes=n;s->outbytes=ob;s->device=device;s->pinned=pin;
        State::check(s->a.init(0),"init");int d,maj,min;State::check(s->a.dev(&d,0),"device");State::check(s->a.attr(&maj,75,d),"major");State::check(s->a.attr(&min,76,d),"minor");State::need(maj==7&&min==0,"SM70");
        State::check(s->a.ctx_create(&s->ctx,0,d),"context");State::check(s->a.load(&s->mod,ptx),"motion PTX");
        for(auto q:std::array<std::pair<V*,const char*>,5>{{{&s->pyr,"pyramid"},{&s->coarse,"coarse"},{&s->rankc,"rank_coarse"},{&s->fine,"fine"},{&s->rankf,"rank_fine"}}}){
            State::check(s->a.function(q.first,s->mod,q.second),"motion symbol");int local=0,shared=0;State::check(s->a.fn_attr(&local,3,*q.first),"local");State::check(s->a.fn_attr(&shared,1,*q.first),"shared");State::need(!local&&!shared,"unbudgeted motion scratch");
        }
        auto alloc=[&](D& q,size_t z){State::check(s->a.alloc(&q,z),"motion alloc");};
        alloc(s->src,n);alloc(s->ref,n);alloc(s->sp,n/4);alloc(s->rp,n/4);alloc(s->cc,b*289*12);alloc(s->cw,b*12);alloc(s->fc,b*26*12);alloc(s->fw,ob);
        State::check(s->a.pin(&s->pin,pin,0),"motion pinned");State::check(s->a.stream_create(&s->stream,1),"motion stream");State::check(s->a.event_create(&s->event,2),"motion event");s_=std::move(s);
    }
    IntegerSearch(const IntegerSearch&)=delete;IntegerSearch& operator=(const IntegerSearch&)=delete;
    ~IntegerSearch(){if(s_)s_->close();}
    size_t device_bytes()const{return s_->device;}size_t pinned_bytes()const{return s_->pinned;}
    std::unique_ptr<hetero::CompletionEvent> submit(const hetero::Operation& op,std::span<const uint8_t> src,std::span<const uint8_t> ref,std::span<Top> out){
        auto s=s_;State::need(!s->terminal&&!s->busy&&s->owner==std::this_thread::get_id()&&src.size()==s->bytes&&ref.size()==s->bytes&&out.size()==s->blocks,"motion submit extent");
        return std::make_unique<hetero::CudaCompletion>(op,[s,src,ref]{
            s->busy=true;auto* p=static_cast<uint8_t*>(s->pin);std::memcpy(p,src.data(),s->bytes);std::memcpy(p+s->bytes,ref.data(),s->bytes);
            State::check(s->a.h2d(s->src,p,s->bytes,s->stream),"source H2D");State::check(s->a.h2d(s->ref,p+s->bytes,s->bytes,s->stream),"reference H2D");
            auto w=s->w,h=s->h,hw=w/2,hh=h/2;unsigned grid=(s->bytes/4+255)/256;
            V pa[]{&s->src,&s->sp,&w,&h},pb[]{&s->ref,&s->rp,&w,&h};s->launch(s->pyr,grid,256,pa);s->launch(s->pyr,grid,256,pb);
            V ca[]{&s->sp,&s->rp,&s->cc,&s->cw,&hw,&hh};s->launch(s->coarse,s->blocks,320,ca);
            V cr[]{&s->cc,&s->cw};s->launch(s->rankc,s->blocks,1,cr);
            V fa[]{&s->src,&s->ref,&s->fc,&s->cw,&w,&h};s->launch(s->fine,s->blocks,32,fa);
            V fr[]{&s->fc,&s->fw};s->launch(s->rankf,s->blocks,1,fr);
            State::check(s->a.d2h(p+2*s->bytes,s->fw,s->outbytes,s->stream),"motion shortlist D2H");
            State::check(s->a.record(s->event,s->stream),"motion event");
        },[s,out]{int rc=s->a.query(s->event);if(rc==600)return false;State::check(rc,"motion event query");std::memcpy(out.data(),static_cast<uint8_t*>(s->pin)+2*s->bytes,s->outbytes);s->busy=false;return true;},[s]{return s->close();});
    }
    bool close(){State::need(!s_->busy,"motion busy");return s_->close();}
};
}

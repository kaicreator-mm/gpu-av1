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
// Half-pixel coordinates; bilinear open-loop diagnostic, not AV1 normative interpolation.
struct HalfCandidate {uint32_t sad,satd;int32_t dx2,dy2;bool operator==(const HalfCandidate&)const=default;};
using HalfTop=std::array<HalfCandidate,5>;
static_assert(sizeof(HalfCandidate)==16&&sizeof(HalfTop)==80);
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
.visible .entry halfpel(.param .u64 src,.param .u64 ref,.param .u64 ints,.param .u64 costs,.param .u32 width,.param .u32 height){
.reg .pred %p<6>;
.reg .b32 %r<48>;
.reg .b32 %v<16>;
.reg .b64 %d<16>;
ld.param.u64 %d0,[src]; ld.param.u64 %d1,[ref]; ld.param.u64 %d2,[ints]; ld.param.u64 %d3,[costs];
ld.param.u32 %r0,[width]; ld.param.u32 %r1,[height];
mov.u32 %r2,%ctaid.x; mov.u32 %r3,%tid.x;
shr.u32 %r4,%r3,4; and.b32 %r5,%r3,15;
div.u32 %r6,%r0,16; div.u32 %r7,%r2,%r6; rem.u32 %r8,%r2,%r6;
shl.b32 %r7,%r7,4; shl.b32 %r8,%r8,4;
mul.wide.u32 %d6,%r2,60; add.u64 %d7,%d2,%d6;
// 4 integer seeds x 9 half-pel neighbours + independent zero.
// Group 37 is padding so all shuffle participants are active.
mov.u32 %r9,0; mov.u32 %r10,0; mov.u32 %r40,0; mov.u32 %r45,0; mov.pred %p1,0;
setp.ge.u32 %p0,%r4,37; @%p0 bra INVALID;
setp.eq.u32 %p0,%r4,36; @%p0 bra COORD;
div.u32 %r29,%r4,9; rem.u32 %r11,%r4,9;
mul.wide.u32 %d12,%r29,12; add.u64 %d13,%d7,%d12;
ld.global.u32 %r12,[%d13]; setp.eq.u32 %p0,%r12,0xffffffff; @%p0 bra INVALID;
ld.global.s32 %r9,[%d13+4]; ld.global.s32 %r10,[%d13+8];
shl.b32 %r9,%r9,1; shl.b32 %r10,%r10,1;
div.u32 %r12,%r11,3; rem.u32 %r11,%r11,3; sub.s32 %r11,%r11,1; sub.s32 %r12,%r12,1;
add.s32 %r9,%r9,%r11; add.s32 %r10,%r10,%r12;
// Skip coordinates already evaluated by an earlier valid seed.
mov.u32 %r30,0;
DUP:
setp.ge.u32 %p0,%r30,%r29; @%p0 bra COORD;
mul.wide.u32 %d12,%r30,12; add.u64 %d13,%d7,%d12;
ld.global.u32 %r31,[%d13]; setp.eq.u32 %p0,%r31,0xffffffff; @%p0 bra DUPNEXT;
ld.global.s32 %r31,[%d13+4]; ld.global.s32 %r32,[%d13+8]; shl.b32 %r31,%r31,1; shl.b32 %r32,%r32,1;
sub.s32 %r31,%r9,%r31; abs.s32 %r31,%r31; sub.s32 %r32,%r10,%r32; abs.s32 %r32,%r32;
setp.le.s32 %p2,%r31,1; setp.le.s32 %p3,%r32,1; and.pred %p4,%p2,%p3; @%p4 bra INVALID;
DUPNEXT: add.u32 %r30,%r30,1; bra DUP;
COORD:
shr.s32 %r13,%r9,1; shr.s32 %r14,%r10,1; and.b32 %r15,%r9,1; and.b32 %r16,%r10,1;
add.s32 %r17,%r8,%r13; add.s32 %r18,%r7,%r14;
mov.u32 %r40,0; mov.u32 %r45,0; mov.pred %p1,0;
setp.lt.s32 %p0,%r9,-32; @%p0 bra INVALID;
setp.gt.s32 %p0,%r9,32; @%p0 bra INVALID;
setp.lt.s32 %p0,%r10,-32; @%p0 bra INVALID;
setp.gt.s32 %p0,%r10,32; @%p0 bra INVALID;
setp.lt.s32 %p0,%r17,0; @%p0 bra INVALID;
setp.lt.s32 %p0,%r18,0; @%p0 bra INVALID;
add.u32 %r30,%r17,16; add.u32 %r30,%r30,%r15; setp.gt.u32 %p0,%r30,%r0; @%p0 bra INVALID;
add.u32 %r30,%r18,16; add.u32 %r30,%r30,%r16; setp.gt.u32 %p0,%r30,%r1; @%p0 bra INVALID;
and.b32 %r23,%r5,3; shl.b32 %r23,%r23,2; shr.u32 %r24,%r5,2; shl.b32 %r24,%r24,2;
add.u32 %r19,%r8,%r23; add.u32 %r20,%r7,%r24; add.u32 %r21,%r17,%r23; add.u32 %r22,%r18,%r24;
sub.u32 %r23,2,%r15; sub.u32 %r24,2,%r16;
mul.lo.u32 %r25,%r23,%r24; mul.lo.u32 %r26,%r15,%r24; mul.lo.u32 %r27,%r23,%r16; mul.lo.u32 %r28,%r15,%r16;
cvt.u64.u32 %d4,%r15; mul.wide.u32 %d5,%r16,%r0;
add.u32 %r30,%r20,0; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,0;
add.u32 %r30,%r22,0; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,0;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v0,%r33,%r38; abs.s32 %r39,%v0; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,0; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,1;
add.u32 %r30,%r22,0; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,1;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v1,%r33,%r38; abs.s32 %r39,%v1; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,0; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,2;
add.u32 %r30,%r22,0; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,2;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v2,%r33,%r38; abs.s32 %r39,%v2; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,0; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,3;
add.u32 %r30,%r22,0; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,3;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v3,%r33,%r38; abs.s32 %r39,%v3; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,1; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,0;
add.u32 %r30,%r22,1; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,0;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v4,%r33,%r38; abs.s32 %r39,%v4; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,1; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,1;
add.u32 %r30,%r22,1; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,1;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v5,%r33,%r38; abs.s32 %r39,%v5; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,1; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,2;
add.u32 %r30,%r22,1; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,2;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v6,%r33,%r38; abs.s32 %r39,%v6; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,1; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,3;
add.u32 %r30,%r22,1; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,3;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v7,%r33,%r38; abs.s32 %r39,%v7; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,2; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,0;
add.u32 %r30,%r22,2; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,0;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v8,%r33,%r38; abs.s32 %r39,%v8; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,2; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,1;
add.u32 %r30,%r22,2; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,1;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v9,%r33,%r38; abs.s32 %r39,%v9; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,2; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,2;
add.u32 %r30,%r22,2; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,2;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v10,%r33,%r38; abs.s32 %r39,%v10; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,2; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,3;
add.u32 %r30,%r22,2; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,3;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v11,%r33,%r38; abs.s32 %r39,%v11; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,3; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,0;
add.u32 %r30,%r22,3; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,0;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v12,%r33,%r38; abs.s32 %r39,%v12; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,3; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,1;
add.u32 %r30,%r22,3; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,1;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v13,%r33,%r38; abs.s32 %r39,%v13; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,3; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,2;
add.u32 %r30,%r22,3; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,2;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v14,%r33,%r38; abs.s32 %r39,%v14; add.u32 %r40,%r40,%r39;
add.u32 %r30,%r20,3; mad.lo.u32 %r31,%r30,%r0,%r19; add.u32 %r31,%r31,3;
add.u32 %r30,%r22,3; mad.lo.u32 %r32,%r30,%r0,%r21; add.u32 %r32,%r32,3;
cvt.u64.u32 %d6,%r31; add.u64 %d7,%d0,%d6;
cvt.u64.u32 %d6,%r32; add.u64 %d8,%d1,%d6;
add.u64 %d9,%d8,%d4; add.u64 %d10,%d8,%d5; add.u64 %d11,%d10,%d4;
ld.global.u8 %r33,[%d7]; ld.global.u8 %r34,[%d8]; ld.global.u8 %r35,[%d9]; ld.global.u8 %r36,[%d10]; ld.global.u8 %r37,[%d11];
mul.lo.u32 %r38,%r34,%r25; mad.lo.u32 %r38,%r35,%r26,%r38; mad.lo.u32 %r38,%r36,%r27,%r38; mad.lo.u32 %r38,%r37,%r28,%r38; add.u32 %r38,%r38,2; shr.u32 %r38,%r38,2;
sub.s32 %v15,%r33,%r38; abs.s32 %r39,%v15; add.u32 %r40,%r40,%r39;
add.s32 %r41,%v0,%v3; add.s32 %r42,%v1,%v2; sub.s32 %r43,%v1,%v2; sub.s32 %r44,%v0,%v3;
add.s32 %v0,%r41,%r42; add.s32 %v1,%r44,%r43; sub.s32 %v2,%r41,%r42; sub.s32 %v3,%r44,%r43;
add.s32 %r41,%v4,%v7; add.s32 %r42,%v5,%v6; sub.s32 %r43,%v5,%v6; sub.s32 %r44,%v4,%v7;
add.s32 %v4,%r41,%r42; add.s32 %v5,%r44,%r43; sub.s32 %v6,%r41,%r42; sub.s32 %v7,%r44,%r43;
add.s32 %r41,%v8,%v11; add.s32 %r42,%v9,%v10; sub.s32 %r43,%v9,%v10; sub.s32 %r44,%v8,%v11;
add.s32 %v8,%r41,%r42; add.s32 %v9,%r44,%r43; sub.s32 %v10,%r41,%r42; sub.s32 %v11,%r44,%r43;
add.s32 %r41,%v12,%v15; add.s32 %r42,%v13,%v14; sub.s32 %r43,%v13,%v14; sub.s32 %r44,%v12,%v15;
add.s32 %v12,%r41,%r42; add.s32 %v13,%r44,%r43; sub.s32 %v14,%r41,%r42; sub.s32 %v15,%r44,%r43;
add.s32 %r41,%v0,%v12; add.s32 %r42,%v4,%v8; sub.s32 %r43,%v4,%v8; sub.s32 %r44,%v0,%v12;
add.s32 %v0,%r41,%r42; add.s32 %v4,%r44,%r43; sub.s32 %v8,%r41,%r42; sub.s32 %v12,%r44,%r43;
add.s32 %r41,%v1,%v13; add.s32 %r42,%v5,%v9; sub.s32 %r43,%v5,%v9; sub.s32 %r44,%v1,%v13;
add.s32 %v1,%r41,%r42; add.s32 %v5,%r44,%r43; sub.s32 %v9,%r41,%r42; sub.s32 %v13,%r44,%r43;
add.s32 %r41,%v2,%v14; add.s32 %r42,%v6,%v10; sub.s32 %r43,%v6,%v10; sub.s32 %r44,%v2,%v14;
add.s32 %v2,%r41,%r42; add.s32 %v6,%r44,%r43; sub.s32 %v10,%r41,%r42; sub.s32 %v14,%r44,%r43;
add.s32 %r41,%v3,%v15; add.s32 %r42,%v7,%v11; sub.s32 %r43,%v7,%v11; sub.s32 %r44,%v3,%v15;
add.s32 %v3,%r41,%r42; add.s32 %v7,%r44,%r43; sub.s32 %v11,%r41,%r42; sub.s32 %v15,%r44,%r43;
abs.s32 %r39,%v0; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v1; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v2; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v3; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v4; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v5; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v6; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v7; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v8; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v9; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v10; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v11; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v12; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v13; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v14; add.u32 %r45,%r45,%r39;
abs.s32 %r39,%v15; add.u32 %r45,%r45,%r39;

add.u32 %r45,%r45,1; shr.u32 %r45,%r45,1;
bra REDUCE;
INVALID: mov.pred %p1,1;
REDUCE:
shfl.sync.bfly.b32 %r46,%r40,8,31,0xffffffff; add.u32 %r40,%r40,%r46;
shfl.sync.bfly.b32 %r46,%r45,8,31,0xffffffff; add.u32 %r45,%r45,%r46;
shfl.sync.bfly.b32 %r46,%r40,4,31,0xffffffff; add.u32 %r40,%r40,%r46;
shfl.sync.bfly.b32 %r46,%r45,4,31,0xffffffff; add.u32 %r45,%r45,%r46;
shfl.sync.bfly.b32 %r46,%r40,2,31,0xffffffff; add.u32 %r40,%r40,%r46;
shfl.sync.bfly.b32 %r46,%r45,2,31,0xffffffff; add.u32 %r45,%r45,%r46;
shfl.sync.bfly.b32 %r46,%r40,1,31,0xffffffff; add.u32 %r40,%r40,%r46;
shfl.sync.bfly.b32 %r46,%r45,1,31,0xffffffff; add.u32 %r45,%r45,%r46;
setp.ne.u32 %p0,%r5,0; @%p0 bra DONE; setp.ge.u32 %p0,%r4,37; @%p0 bra DONE;
@%p1 mov.u32 %r40,0xffffffff; @%p1 mov.u32 %r45,0xffffffff;
mad.lo.u32 %r30,%r2,37,%r4; mul.wide.u32 %d6,%r30,16; add.u64 %d7,%d3,%d6;
st.global.u32 [%d7],%r40; st.global.u32 [%d7+4],%r45; st.global.u32 [%d7+8],%r9; st.global.u32 [%d7+12],%r10;
DONE: ret;
}
.visible .entry rank_half(.param .u64 costs,.param .u64 result){
.reg .pred %p<5>;
.reg .b32 %r<24>;
.reg .b64 %d<10>;
ld.param.u64 %d0,[costs]; ld.param.u64 %d1,[result];
mov.u32 %r0,%ctaid.x; mov.u32 %r1,%tid.x;
mul.wide.u32 %d2,%r0,592; add.u64 %d3,%d0,%d2;
mul.wide.u32 %d4,%r0,80; add.u64 %d5,%d1,%d4;
setp.ge.u32 %p0,%r1,4; @%p0 bra INITZERO;
mul.wide.u32 %d6,%r1,16; add.u64 %d7,%d5,%d6;
st.global.u32 [%d7],0xffffffff; st.global.u32 [%d7+4],0xffffffff; st.global.u32 [%d7+8],0; st.global.u32 [%d7+12],0;
INITZERO:
setp.ne.u32 %p0,%r1,36; @%p0 bra SYNC;
ld.global.u32 %r2,[%d3+576]; ld.global.u32 %r3,[%d3+580];
st.global.u32 [%d5+64],%r2; st.global.u32 [%d5+68],%r3; st.global.u32 [%d5+72],0; st.global.u32 [%d5+76],0;
SYNC: bar.sync 0;
setp.ge.u32 %p0,%r1,37; @%p0 bra DONE;
// Detect zero already represented by a valid nonzero-seed candidate.
mov.u32 %r18,1; mov.u32 %r19,0;
ZERO_SCAN:
mul.wide.u32 %d8,%r19,16; add.u64 %d9,%d3,%d8;
ld.global.u32 %r16,[%d9+4]; setp.eq.u32 %p0,%r16,0xffffffff; @%p0 bra ZERO_NEXT;
ld.global.s32 %r16,[%d9+8]; ld.global.s32 %r17,[%d9+12]; or.b32 %r16,%r16,%r17; setp.eq.u32 %p0,%r16,0; @%p0 mov.u32 %r18,0; @%p0 bra ZERO_DONE;
ZERO_NEXT: add.u32 %r19,%r19,1; setp.lt.u32 %p0,%r19,36; @%p0 bra ZERO_SCAN;
ZERO_DONE:
setp.eq.u32 %p0,%r1,36; setp.eq.u32 %p1,%r18,0; and.pred %p2,%p0,%p1; @%p2 bra DONE;
mul.wide.u32 %d6,%r1,16; add.u64 %d7,%d3,%d6;
ld.global.u32 %r2,[%d7]; ld.global.u32 %r3,[%d7+4]; ld.global.s32 %r4,[%d7+8]; ld.global.s32 %r5,[%d7+12];
setp.eq.u32 %p0,%r3,0xffffffff; @%p0 bra DONE;
mov.u32 %r6,0; mov.u32 %r7,0;
SCAN:
setp.eq.u32 %p0,%r7,36; setp.eq.u32 %p1,%r18,0; and.pred %p2,%p0,%p1; @%p2 bra SKIP;
mul.wide.u32 %d8,%r7,16; add.u64 %d9,%d3,%d8;
ld.global.u32 %r8,[%d9]; ld.global.u32 %r9,[%d9+4]; ld.global.s32 %r10,[%d9+8]; ld.global.s32 %r11,[%d9+12];
setp.lt.u32 %p0,%r9,%r3; @%p0 bra LESS; setp.ne.u32 %p0,%r9,%r3; @%p0 bra SKIP;
setp.lt.u32 %p0,%r8,%r2; @%p0 bra LESS; setp.ne.u32 %p0,%r8,%r2; @%p0 bra SKIP;
setp.lt.s32 %p0,%r11,%r5; @%p0 bra LESS; setp.ne.s32 %p0,%r11,%r5; @%p0 bra SKIP;
setp.ge.s32 %p0,%r10,%r4; @%p0 bra SKIP;
LESS: add.u32 %r6,%r6,1;
SKIP: add.u32 %r7,%r7,1; setp.lt.u32 %p0,%r7,37; @%p0 bra SCAN;
setp.ge.u32 %p0,%r6,4; @%p0 bra DONE;
mul.wide.u32 %d6,%r6,16; add.u64 %d7,%d5,%d6;
st.global.u32 [%d7],%r2; st.global.u32 [%d7+4],%r3; st.global.u32 [%d7+8],%r4; st.global.u32 [%d7+12],%r5;
DONE: ret;
}
)ptx";
class IntegerSearch {
    using V=void*;using D=uint64_t;
    struct State {
        hetero::CudaDriver a;V ctx{},mod{},stream{},event{},pyr{},coarse{},rankc{},fine{},rankf{},half{},rankh{},pin{};
        D src{},ref{},sp{},rp{},cc{},cw{},fc{},fw{},hc{},hw{};
        unsigned w{},h{},blocks{};size_t bytes{},outbytes{},halfbytes{},device{},pinned{};bool fractional{},busy{},terminal{},safe{};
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
                for(D p:{src,ref,sp,rp,cc,cw,fc,fw,hc,hw})if(p)pass(a.free(p));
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
    IntegerSearch(const hetero::ResourceProfile& p,unsigned w,unsigned h,bool fractional=false){
        using hetero::Resource;
        State::need(p.snapshot&&p.gpu_admitted&&p.admitted.valid()&&w>=32&&h>=32&&w<=1920&&h<=1088&&w%16==0&&h%16==0,"motion admission geometry");
        size_t n=size_t(w)*h,b=n/256,ob=b*sizeof(Top);
        size_t device=2*n+n/2+b*(289*12+12+26*12+sizeof(Top)),pin=2*n+ob;
        const size_t hb=fractional?b*sizeof(HalfTop):0;device+=fractional?b*(37*sizeof(HalfCandidate)+sizeof(HalfTop)):0;pin+=hb;
        State::need(device<=p.admitted[Resource::device_bytes]&&pin<=p.admitted[Resource::pinned_bytes]&&p.admitted[Resource::task_slots]&&p.admitted[Resource::event_slots],"motion allocation bound");
        auto s=std::make_shared<State>();s->w=w;s->h=h;s->blocks=b;s->bytes=n;s->outbytes=ob;s->device=device;s->pinned=pin;s->fractional=fractional;s->halfbytes=hb;
        State::check(s->a.init(0),"init");int d,maj,min;State::check(s->a.dev(&d,0),"device");State::check(s->a.attr(&maj,75,d),"major");State::check(s->a.attr(&min,76,d),"minor");State::need(maj==7&&min==0,"SM70");
        State::check(s->a.ctx_create(&s->ctx,0,d),"context");State::check(s->a.load(&s->mod,ptx),"motion PTX");
        for(auto q:std::array<std::pair<V*,const char*>,5>{{{&s->pyr,"pyramid"},{&s->coarse,"coarse"},{&s->rankc,"rank_coarse"},{&s->fine,"fine"},{&s->rankf,"rank_fine"}}}){
            State::check(s->a.function(q.first,s->mod,q.second),"motion symbol");int local=0,shared=0;State::check(s->a.fn_attr(&local,3,*q.first),"local");State::check(s->a.fn_attr(&shared,1,*q.first),"shared");State::need(!local&&!shared,"unbudgeted motion scratch");
        }
        if(fractional){
            for(auto q:std::array<std::pair<V*,const char*>,2>{{{&s->half,"halfpel"},{&s->rankh,"rank_half"}}}){
                State::check(s->a.function(q.first,s->mod,q.second),"half symbol");int local=0,shared=0;State::check(s->a.fn_attr(&local,3,*q.first),"half local");State::check(s->a.fn_attr(&shared,1,*q.first),"half shared");State::need(!local&&!shared,"unbudgeted half scratch");
            }
        }
        auto alloc=[&](D& q,size_t z){State::check(s->a.alloc(&q,z),"motion alloc");};
        alloc(s->src,n);alloc(s->ref,n);alloc(s->sp,n/4);alloc(s->rp,n/4);alloc(s->cc,b*289*12);alloc(s->cw,b*12);alloc(s->fc,b*26*12);alloc(s->fw,ob);if(fractional){alloc(s->hc,b*37*sizeof(HalfCandidate));alloc(s->hw,hb);}
        State::check(s->a.pin(&s->pin,pin,0),"motion pinned");State::check(s->a.stream_create(&s->stream,1),"motion stream");State::check(s->a.event_create(&s->event,2),"motion event");s_=std::move(s);
    }
    IntegerSearch(const IntegerSearch&)=delete;IntegerSearch& operator=(const IntegerSearch&)=delete;
    ~IntegerSearch(){if(s_)s_->close();}
    size_t device_bytes()const{return s_->device;}size_t pinned_bytes()const{return s_->pinned;}
    std::unique_ptr<hetero::CompletionEvent> submit(const hetero::Operation& op,std::span<const uint8_t> src,std::span<const uint8_t> ref,std::span<Top> out,std::span<HalfTop> halfout={}){
        auto s=s_;State::need(!s->terminal&&!s->busy&&s->owner==std::this_thread::get_id()&&src.size()==s->bytes&&ref.size()==s->bytes&&out.size()==s->blocks&&(halfout.empty()||(s->fractional&&halfout.size()==s->blocks)),"motion submit extent");
        return std::make_unique<hetero::CudaCompletion>(op,[s,src,ref,halfout]{
            s->busy=true;auto* p=static_cast<uint8_t*>(s->pin);std::memcpy(p,src.data(),s->bytes);std::memcpy(p+s->bytes,ref.data(),s->bytes);
            State::check(s->a.h2d(s->src,p,s->bytes,s->stream),"source H2D");State::check(s->a.h2d(s->ref,p+s->bytes,s->bytes,s->stream),"reference H2D");
            auto w=s->w,h=s->h,hw=w/2,hh=h/2;unsigned grid=(s->bytes/4+255)/256;
            V pa[]{&s->src,&s->sp,&w,&h},pb[]{&s->ref,&s->rp,&w,&h};s->launch(s->pyr,grid,256,pa);s->launch(s->pyr,grid,256,pb);
            V ca[]{&s->sp,&s->rp,&s->cc,&s->cw,&hw,&hh};s->launch(s->coarse,s->blocks,320,ca);
            V cr[]{&s->cc,&s->cw};s->launch(s->rankc,s->blocks,1,cr);
            V fa[]{&s->src,&s->ref,&s->fc,&s->cw,&w,&h};s->launch(s->fine,s->blocks,32,fa);
            V fr[]{&s->fc,&s->fw};s->launch(s->rankf,s->blocks,1,fr);
            if(!halfout.empty()){
                V ha[]{&s->src,&s->ref,&s->fw,&s->hc,&w,&h};s->launch(s->half,s->blocks,608,ha);
                V hr[]{&s->hc,&s->hw};s->launch(s->rankh,s->blocks,64,hr);
                State::check(s->a.d2h(p+2*s->bytes+s->outbytes,s->hw,s->halfbytes,s->stream),"half shortlist D2H");
            }
            State::check(s->a.d2h(p+2*s->bytes,s->fw,s->outbytes,s->stream),"motion shortlist D2H");
            State::check(s->a.record(s->event,s->stream),"motion event");
        },[s,out,halfout]{int rc=s->a.query(s->event);if(rc==600)return false;State::check(rc,"motion event query");std::memcpy(out.data(),static_cast<uint8_t*>(s->pin)+2*s->bytes,s->outbytes);if(!halfout.empty())std::memcpy(halfout.data(),static_cast<uint8_t*>(s->pin)+2*s->bytes+s->outbytes,s->halfbytes);s->busy=false;return true;},[s]{return s->close();});
    }
    bool close(){State::need(!s_->busy,"motion busy");return s_->close();}
};
}

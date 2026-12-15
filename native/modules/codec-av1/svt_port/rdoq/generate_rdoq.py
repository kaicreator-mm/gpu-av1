#!/usr/bin/env python3
"""Generate portable full optimize_b from pinned SVT2.3.0, preserving upstream helpers.
Source is private A01 tree. Generated code retains upstream copyright/license.
"""
import re,sys,pathlib
root=pathlib.Path(sys.argv[1])/'Source/Lib/Codec'
f=(root/'full_loop.c').read_text();c=(root/'coefficients.h').read_text();u=(root/'common_utils.h').read_text();r=(root/'rd_cost.c').read_text()
def fn(s,name):
 m=re.search(r'(?m)^(?:static\s+)?(?:INLINE\s+|AOM_FORCE_INLINE\s+)?[\w *]+?\b'+name+r'\s*\(',s);assert m,name
 a=s.index('{',m.start());i=a+1;d=1
 while d:
  d+=(s[i]=='{')-(s[i]=='}');i+=1
 return s[m.start():i]
def table(s,name):
 m=re.search(r'(?m)^static const [^\n;]+?\b'+name+r'\s*\[[^;]+?=\s*\{',s);assert m,name
 return s[m.start():s.index('};',m.end())+2]
pre=r'''// Generated from SVT-AV1 2.3.0; upstream BSD and AOM patent terms apply.
#pragma once
#ifdef __CUDACC__
#define R9_FN __device__ __forceinline__
#define R9_TABLE static __device__ const
typedef unsigned char uint8_t;typedef signed char int8_t;typedef short int16_t;typedef unsigned short uint16_t;
typedef unsigned int uint32_t;typedef int int32_t;typedef long long int64_t;
#else
#include <stdint.h>
#include <cassert>
#include <cstdlib>
#include <cstring>
#define R9_FN inline
#define R9_TABLE static const
#endif
#define AOMMIN(a,b) ((a)<(b)?(a):(b))
#define ROUND_POWER_OF_TWO(x,n) (((x)+((1<<(n))>>1))>>(n))
#define RDCOST(RM,R,D) (ROUND_POWER_OF_TWO(((int64_t)(R))*((int64_t)(RM)),9)+((int64_t)(D)*128))
#define av1_cost_literal(n) ((n)*512)
#define NUM_BASE_LEVELS 2
#define COEFF_BASE_RANGE 12
#define AOM_QM_BITS 5
#define TX_PAD_HOR_LOG2 2
#define TX_PAD_HOR 4
#define TX_PAD_TOP 2
#define TX_PAD_BOTTOM 4
#define TX_PAD_END 16
#define TX_PAD_2D ((64+4)*(64+6)+16)
#ifndef INT8_MAX
#define INT8_MAX 127
#endif
#define NZ_MAP_CTX_0 26
#define NZ_MAP_CTX_5 31
#define NZ_MAP_CTX_10 36
#define TX_SIZES_ALL 19
#define TX_TYPES 16
#define REF_TYPES 2
#define PLANE_TYPES 2
#define TUNE_CHROMA_SSIM 0
typedef int32_t TranLow;typedef uint8_t QmVal;typedef int TxSize;typedef int TxClass;
enum{TX_CLASS_2D=0,TX_CLASS_HORIZ=1,TX_CLASS_VERT=2};
struct LvMapEobCost{int32_t eob_cost[2][11];};
struct LvMapCoeffCost{int32_t txb_skip_cost[13][2],base_eob_cost[4][3],base_cost[42][8],eob_extra_cost[22][2],dc_sign_cost[3][2],lps_cost[21][26];};
static_assert(sizeof(LvMapCoeffCost)==3880 && sizeof(LvMapEobCost)==88,"rate ABI");
struct Txb {uint32_t n,eob,tx_size,tx_type,plane,is_inter,fast,use_sharpness,delta_q_present,picture_qp,lambda;int32_t txb_skip_context,dc_sign_context;uint32_t sq_size,early_exit_th,qindex,has_iq,shift;};
R9_FN int get_msb(uint32_t v){int n=0;while(v>>=1)++n;return n;}
R9_FN int clamp(int v,int lo,int hi){return v<lo?lo:v>hi?hi:v;}
'''
# Correct ABI verified against snapshots below; sum 26+12+336+44+6+546 =970.
parts=[pre]
for name in ['eb_k_eob_group_start','eb_k_eob_offset_bits']:parts.append(table(u,name))
for name in ['av1_get_tx_scale_tab','get_txb_bwl_tab','get_txb_wide_tab','get_txb_high_tab']:parts.append(table((root/'full_loop.h').read_text(),name))
parts.append(table((root/'cabac_context_model.h').read_text(),'tx_type_to_class'))
parts.append(table((root/'md_process.h').read_text(),'quantizer_to_qindex'))
parts.append(table(c,'nz_map_ctx_offset_1d'))
names=re.findall(r'(?m)^static const int8_t (eb_av1_nz_map_ctx_offset_\w+)\[',c)
for n in names:parts.append(table(c,n))
# pointer table -> direct switch (device-safe, no runtime host pointer table)
p=table(c,'eb_av1_nz_map_ctx_offset')
mapping=re.findall(r'\b(eb_av1_nz_map_ctx_offset_\w+)\s*,',p);assert len(mapping)==19,mapping
parts.append('R9_FN int offset_2d(int tx,int ci){switch(tx){'+''.join('case %d:return %s[ci];'%(i,n) for i,n in enumerate(mapping))+'default:return 0;}}')
for n in ['get_lower_levels_ctx_eob','get_br_ctx_eob','get_padded_idx','get_nz_mag','get_nz_map_ctx_from_stats','get_lower_levels_ctx']:
 if n=='get_nz_mag':parts.append(table(c,'clip_max3'))
 parts.append(fn(c,n).replace('eb_av1_nz_map_ctx_offset[tx_size][coeff_idx]','offset_2d(tx_size,coeff_idx)'))
parts.append(fn(u,'get_br_ctx'));parts.append(fn(u,'set_levels'))
parts.append(fn(r,'svt_av1_txb_init_levels_c'))
# Exact contiguous helper region up to enum declaration; all optimize_b rate and reverse-scan helpers.
parts.append(f[f.index('static const int8_t eob_to_pos_small'):f.index('enum {\n    NO_AQ')])
parts.append(table(f,'plane_rd_mult'))
parts.append(fn(f,'update_coeff_eob_fast'))
body=fn(f,'svt_av1_optimize_b')
start=body.index('    const int             non_skip_cost')
body=body[start:body.rindex('}')]
for a,b in {
 'ctx->blk_geom->sq_size':'j.sq_size','svt_log2f':'get_msb','ctx->rdoq_ctrls.early_exit_th':'j.early_exit_th','ctx->sb_ptr->qindex':'j.qindex','p->dequant_qtx':'dequant','qparam->iqmatrix':'iqmatrix','svt_av1_txb_init_levels(':'svt_av1_txb_init_levels_c('
}.items():body=body.replace(a,b)
parts.append(r'''R9_FN void optimize(Txb j,const TranLow*coeff_ptr,TranLow*qcoeff_ptr,TranLow*dqcoeff_ptr,uint16_t*eob,const int16_t*scan,const int16_t*dequant,const QmVal*iqmatrix,const LvMapCoeffCost*txb_costs,const LvMapEobCost*txb_eob_costs){
    int sharpness=0,fast_mode=j.fast,plane=j.plane,is_inter=j.is_inter,use_sharpness=j.use_sharpness,delta_q_present=j.delta_q_present,picture_qp=j.picture_qp;
    uint32_t lambda=j.lambda; int tx_size=j.tx_size,shift=j.shift,plane_type=plane,tx_class=tx_type_to_class[j.tx_type],bwl=get_txb_bwl_tab[tx_size],width=get_txb_wide_tab[tx_size],height=get_txb_high_tab[tx_size];
    int txb_skip_context=j.txb_skip_context,dc_sign_context=j.dc_sign_context;
'''+body+'}')
s='\n'.join(parts)
s=re.sub(r'\bstatic\s+(?:INLINE|AOM_FORCE_INLINE)\s+', 'R9_FN ',s)
s=re.sub(r'(?m)^static int get_eob_cost','R9_FN int get_eob_cost',s)
s=re.sub(r'(?m)^void svt_av1_txb_init_levels_c','R9_FN void svt_av1_txb_init_levels_c',s)
s=s.replace('static const','R9_TABLE') # restore macro definitions
s=s.replace('#define R9_TABLE R9_TABLE','#define R9_TABLE static const')
s=s.replace('R9_TABLE static __device__ const','R9_TABLE static __device__ const')
# Device memset is not guaranteed in NVRTC; simple exact loops.
s=s.replace('memset(levels - TX_PAD_TOP * stride, 0, sizeof(*levels) * TX_PAD_TOP * stride);','for(int i=-TX_PAD_TOP*stride;i<0;i++)levels[i]=0;')
s=s.replace('memset(levels + stride * height, 0, sizeof(*levels) * (TX_PAD_BOTTOM * stride + TX_PAD_END));','for(int i=0;i<TX_PAD_BOTTOM*stride+TX_PAD_END;i++)levels[stride*height+i]=0;')
pathlib.Path('rdoq_generated.hpp').write_text(s)
print('GENERATED',len(s),len(names))

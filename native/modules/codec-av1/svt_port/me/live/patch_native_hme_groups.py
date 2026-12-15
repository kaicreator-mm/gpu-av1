#!/usr/bin/env python3
"""Private A02 tree: explicit per-reference HME quadrant ready groups.
Requires patch_live_me.py. Default remains the synchronous original route.
"""
from pathlib import Path
import sys,re
p=Path(sys.argv[1])/'Source/Lib/Codec/motion_estimation.c';s=p.read_text()
assert 'r9_me_live_hme(' in s and 'R9HmeGroup' not in s
anchor='#define svt_sad_loop_kernel(...) r9_me_live_hme(me_ctx->me_type,__LINE__,__VA_ARGS__)'
assert s.count(anchor)==1
helper=r'''
// Only the native per-reference quadrant owner may enqueue. Outputs belong
// to distinct MeContext entries, source/reference pixels stay borrowed until
// this group flushes. No cross-level, cross-SB or cross-reference deferral.
typedef struct {
 R9HmeV1 j;uint64_t*sad;int16_t*x,*y;
 int16_t sw,sh,ox,oy;uint8_t factor,sad_factor;int type,site;
} R9HmePending;
typedef struct {unsigned count;R9HmePending pending[16];} R9HmeGroup;
static int (*r9_hme_batch_call)(const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);
static _Atomic uint64_t r9_group_count,r9_group_jobs,r9_group_multi,r9_group_multi_jobs,r9_group_max,r9_group_fallback;
static _Atomic uint64_t r9_group_levels[3];
static void r9_group_post(R9HmePending*e){
 *e->sad *= e->sad_factor;
 *e->x += e->ox;*e->x *= e->factor;
 *e->y += e->oy;*e->y *= e->factor;
}
static void r9_group_original(R9HmePending*e){
 r9_sad(e->site,(uint8_t*)e->j.src,e->j.ss,(uint8_t*)e->j.ref,e->j.rs,e->j.bh,e->j.bw,e->sad,e->x,e->y,e->j.raw,e->j.skip,e->sw,e->sh);
}
static void r9_group_flush(R9HmeGroup*g){
 unsigned n=g->count;if(!n)return;
 R9HmeV1 jobs[16];R9HmeOutV1 out[16];int32_t status[16];
 for(unsigned i=0;i<n;i++)jobs[i]=g->pending[i].j;
 if(r9_hme_batch_call(jobs,n,out,status)!=0){fprintf(stderr,"R9 HME group backend failure\n");abort();}
 atomic_fetch_add(&r9_group_count,1);atomic_fetch_add(&r9_group_jobs,n);
 if(n>1){atomic_fetch_add(&r9_group_multi,1);atomic_fetch_add(&r9_group_multi_jobs,n);}
 uint64_t m=atomic_load(&r9_group_max);while(m<n&&!atomic_compare_exchange_weak(&r9_group_max,&m,n)){}
 for(unsigned i=0;i<n;i++){
  R9HmePending*e=&g->pending[i];unsigned level=e->factor==4?0:e->factor==2?1:2;atomic_fetch_add(&r9_group_levels[level],1);
  if(status[i]==1){r9_group_original(e);atomic_fetch_add(&r9_group_fallback,1);atomic_fetch_add(&r9_hme_fallback,1);}
  else if(status[i]==0){
   if(r9_me_verify){r9_group_original(e);if(out[i].sad!=*e->sad||out[i].x!=*e->x||out[i].y!=*e->y){fprintf(stderr,"R9 group HME mismatch site=%d\n",e->site);abort();}atomic_fetch_add(&r9_hme_checked,1);}
   *e->sad=out[i].sad;*e->x=(int16_t)out[i].x;*e->y=(int16_t)out[i].y;atomic_fetch_add(&r9_hme_used,1);
  }else{fprintf(stderr,"R9 HME group item failure\n");abort();}
  r9_group_post(e);
 }
 g->count=0;
}
static void r9_group_search(R9HmeGroup*g,int type,int site,int16_t ox,int16_t oy,uint8_t factor,uint8_t sad_factor,
 uint8_t*src,uint32_t ss,uint8_t*ref,uint32_t rs,uint32_t bh,uint32_t bw,uint64_t*sad,int16_t*x,int16_t*y,uint32_t raw,uint8_t skip,int16_t sw,int16_t sh){
 pthread_once(&r9_me_once,r9_me_live_init);
 R9HmePending e={{src,ref,ss,rs,raw,bw,bh,(uint32_t)sw,(uint32_t)sh,skip,*x,*y},sad,x,y,sw,sh,ox,oy,factor,sad_factor,type,site};
 if(!r9_hme_batch_call||type!=ME_OPEN_LOOP||sw<=0||sh<=0){
  r9_group_flush(g);r9_me_live_hme(type,site,src,ss,ref,rs,bh,bw,sad,x,y,raw,skip,sw,sh);r9_group_post(&e);return;
 }
 if(g->count==16)r9_group_flush(g);
 // Outputs must be distinct within this group.
 for(unsigned i=0;i<g->count;i++)if(g->pending[i].sad==sad||g->pending[i].x==x||g->pending[i].y==y){fprintf(stderr,"R9 HME group alias\n");abort();}
 g->pending[g->count++]=e;
}
__attribute__((destructor))static void r9_group_report(void){
 if(r9_hme_batch_call)fprintf(stderr,"R9_HME_GROUP groups=%" PRIu64 " jobs=%" PRIu64 " multi=%" PRIu64 " multi_jobs=%" PRIu64 " max=%" PRIu64 " fallback=%" PRIu64 " l0=%" PRIu64 " l1=%" PRIu64 " l2=%" PRIu64 "\n",atomic_load(&r9_group_count),atomic_load(&r9_group_jobs),atomic_load(&r9_group_multi),atomic_load(&r9_group_multi_jobs),atomic_load(&r9_group_max),atomic_load(&r9_group_fallback),atomic_load(&r9_group_levels[0]),atomic_load(&r9_group_levels[1]),atomic_load(&r9_group_levels[2]));
}
'''
# loader symbol declaration must precede once initializer
decl='static int (*r9_hme_batch_call)(const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);'
helper=helper.replace(decl,'')
a='static void r9_me_live_init(void){';assert s.count(a)==1;s=s.replace(a,decl+'\n'+a)
a=' const char*v=getenv("R9_ME_VERIFY");r9_me_verify=v&&strcmp(v,"1")==0;'
assert s.count(a)==1
s=s.replace(a,a+'''
 const char*b=getenv("R9_ME_BATCH");if(b&&strcmp(b,"1")==0){
  r9_hme_batch_call=(int(*)(const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*))dlsym(h,"r9_me_hme_batch_v1");
  if(!r9_hme_batch_call){fprintf(stderr,"R9 HME batch ABI missing\\n");abort();}
 }
''')
s=s.replace(anchor,anchor+'\n'+helper)
# Split each native search into descriptor creation and delayed postprocess.
# Keep all native boundary clipping and strategy unchanged.
for level,factor in enumerate((4,2,1)):
 name='hme_level_'+str(level)
 pattern=r'(?m)^(?:static )?void '+name+r'\('
 m=re.search(pattern,s);assert m
 start=m.start();end=s.index('\n}',start)+2
 body=s[start:end];body=body.replace(name+'(',name+'(R9HmeGroup *r9_group, ',1)
 # L2 is only called in this translation unit; preserve original linkage.
 a='    svt_sad_loop_kernel(';assert body.count(a)==1
 body=body.replace(a,'    r9_group_search(r9_group,me_ctx->me_type,__LINE__,sa_origin_x,sa_origin_y,'+str(factor)+',me_ctx->hme_search_method==FULL_SAD_SEARCH?1:2,',1)
 pos=body.index('\n    *best_sad =',body.index('r9_group_search'))
 body=body[:pos]+'\n    return;\n}'
 s=s[:start]+body+s[end:]
 # Owner group starts immediately before quadrant loop and drains immediately
 # after it, before any native consumer or next reference.
 owner='static void hme_level'+str(level)+'_b64('
 start=s.index(owner);end=s.index('\n}',start)+2;body=s[start:end]
 call=re.compile(re.escape(name)+r'\(\s*me_ctx,');matches=list(call.finditer(body));assert len(matches)==1,name
 at=matches[0].start()
 loop=body.rfind('                for (uint8_t sr_h = 0;',0,at);assert loop>=0
 # Find matching brace of outer quadrant loop.
 brace=body.index('{',loop);j=brace+1;depth=1
 while depth:
  depth+=(body[j]=='{')-(body[j]=='}');j+=1
 body=body[:j]+'\n                r9_group_flush(&r9_group);'+body[j:]
 body=body[:loop]+'                R9HmeGroup r9_group={0};\n'+body[loop:]
 body=call.sub(name+'(&r9_group,me_ctx,',body,count=1)
 s=s[:start]+body+s[end:]
p.write_text(s);print('R9_NATIVE_HME_READY_GROUP_PATCH_OK')

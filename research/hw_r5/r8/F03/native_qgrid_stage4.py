"""F03 stage4: explicit CPU-I/GPU-P ownership for Q outside legacy intra coverage.
No implicit fallback, no wider coefficient domain, no packet or quality gate change.
"""
import pathlib,hashlib,sys,shutil
src,dst=map(pathlib.Path,sys.argv[1:]);assert not dst.exists();shutil.copytree(src,dst,symlinks=True)
def one(s,a,b):
 assert s.count(a)==1,(a,s.count(a));return s.replace(a,b,1)
def edit(path,pin,fn):
 p=dst/path;assert hashlib.sha256(p.read_bytes()).hexdigest()==pin,path;p.write_text(fn(p.read_text()))
def quant(s):
 return one(s,'inline unsigned native_qcontext()', 'inline bool native_gpu_intra(){const auto q=native_qindex();return q>=128&&q<=208;}\ninline unsigned native_qcontext()')
edit("native/include/gav1/native_quantizer.hpp","824b5f9096429b281265a3cec044fbef4d4a221601f28657a46f9011d79f6a58",quant)
def pack(s):
 s=one(s,'std::span<const int> bases,std::span<const int64_t> norms){','std::span<const int> bases,std::span<const int64_t> norms,bool inter_only=false){')
 s=one(s,'if(t[0]<=1||t[0]>2047||t[1]>-255||t[1+2*(t[0]-1)]<255)','if(t[0]<=1||t[0]>2047||(!inter_only&&(t[1]>-255||t[1+2*(t[0]-1)]<255)))')
 s=one(s,'if(gap<=0||gap>int(4>>sh))','if(gap<=0||(!inter_only&&gap>int(4>>sh)))')
 s=one(s,'  for(int j=1;j<t[0];++j){','''  if(inter_only){
   bool zero=false;
   for(int j=0;j<t[0];++j){const int r=t[1+2*j],q=t[2+2*j];
    if(r<-256||r>256||q<-1023||q>1023)throw std::invalid_argument("inter level domain");
    zero|=r==0&&q==0;
   }
   if(!zero)throw std::invalid_argument("inter zero candidate");
  }
  for(int j=1;j<t[0];++j){''')
 return s
edit("native/modules/codec-av1/physical/include/gav1/numeric_table_pack.hpp","11391de841867f62d0a92b9060f4c22441085849b51f502371d81602448f0750",pack)
def resident(s):
 s=one(s,'native_qindex()==208||(compact&&event_mode&&fused_mode&&native_qindex()>=128&&native_qindex()<=192)','native_qindex()==208||(compact&&event_mode&&fused_mode)')
 s=one(s,'pack_numeric_tables(tables.levels,tables.bases,tables.norms)','pack_numeric_tables(tables.levels,tables.bases,tables.norms,!native_gpu_intra())')
 s=one(s,'  need(strategy==ResidentNumericStrategy::reference||strategy==ResidentNumericStrategy::sm70_parallel_projection||intra,"numeric strategy");','''  need(strategy==ResidentNumericStrategy::reference||strategy==ResidentNumericStrategy::sm70_parallel_projection||intra,"numeric strategy");
  need(native_gpu_intra()||(shared&&!intra&&strategy==ResidentNumericStrategy::reference),"explicit inter-only Q provider");''')
 s=one(s,'   if(intra)intra_prepare_fn=prepare_fn;','   if(intra)intra_prepare_fn=prepare_fn;\n   else if(!native_gpu_intra())inter_prepare_fn=prepare_fn;')
 return s
edit("native/modules/codec-av1/physical/src/resident_numeric.cpp","98c5e947bbe48415becc02fe343be373f5fb5b539865a1eda938bdbe06ca39fb",resident)
def continuous(s):
 s=one(s,'#include "continuous_reference.hpp"','#include "continuous_reference.hpp"\n#include "gav1/native_quantizer.hpp"')
 s=one(s,'    ContinuousNumericReceipt r;','    const bool host_key=!native_gpu_intra();\n    require(!host_key||persistent,"explicit inter-only persistent scope");\n    ContinuousNumericReceipt r;')
 s=one(s,'        r.codec=continuous_reference_gop','        IntraAnalysisExecutor selected_intra=host_key?IntraAnalysisExecutor{}:intra;\n        r.codec=continuous_reference_gop')
 s=one(s,'require(bool(session)==(persistent&&i>0)&&r.closed==i','require(bool(session)==(persistent&&i>unsigned(host_key))&&r.closed==i')
 s=one(s,'                if(!session){session=','                if(host_key&&i==0)return raw;\n                if(!session){session=')
 s=one(s,'                require(session&&bound&&!session->failed(),"continuous session retirement");','                if(host_key&&i==0){require(!session&&!bound,"CPU I ownership");++r.closed;sink(i,out);return;}\n                require(session&&bound&&!session->failed(),"continuous session retirement");')
 s=one(s,'            },{},group,numeric,intra,','            },{},group,numeric,selected_intra,')
 s=one(s,'                require(session&&!session->failed()&&!context->failed(),"continuous provider");','''                if(host_key&&intra_frame){
                    require(!session&&!f.numeric_group&&!f.intra_prepare,"CPU I frontier ownership");
                    for(auto& t:f.tasks){t.run();if(t.commit)t.commit();}
                    return;
                }
                require(session&&!session->failed()&&!context->failed(),"continuous provider");''')
 s=one(s,'        require(!session&&r.closed==count&&r.sessions==(persistent?1u:count)&&r.physical_closes==r.sessions&&r.advances==count-r.sessions&&r.key.batches&&\n            (count==1||r.inter.batches)&&!context->failed(),"continuous numeric GOP retirement");','''        const unsigned gpu_frames=count-unsigned(host_key);
        require(!session&&r.closed==count&&r.sessions==(persistent?unsigned(gpu_frames>0):gpu_frames)&&r.physical_closes==r.sessions&&r.advances==gpu_frames-r.sessions&&
            (host_key?!r.key.batches:bool(r.key.batches))&&(count==1||r.inter.batches)&&!context->failed(),"continuous numeric GOP retirement");''')
 return s
edit("native/apps/r8_cli/continuous_numeric.hpp","fd0146544607563146e097f9e4fa630e07e4c9ac7f9ede77b2b2dad0c21b1359",continuous)
def cli(s):
 s=one(s,'        if(gpu_q)need(gav1::native_qindex()>=128&&gav1::native_qindex()<=208,"extended Q GPU coverage");','        const bool host_key=gpu_q&&!gav1::native_gpu_intra();')
 s=one(s,'                need(closed==frames&&uploads==frames&&sessions==(persistent_physical?gops:frames)&&physical_closes==sessions&&advances==frames-sessions','''                const unsigned gpu_frames=frames-(host_key?gops:0);
                const unsigned gpu_gops=gops-unsigned(host_key&&frames%gop==1);
                need(closed==frames&&uploads==gpu_frames&&sessions==(persistent_physical?gpu_gops:gpu_frames)&&physical_closes==sessions&&advances==gpu_frames-sessions''')
 s=one(s,'                key_phase.write(summary);summary<<",\\"inter\\":";','                key_phase.write(summary);summary<<",\\"cpu_key_frames\\":"<<(host_key?gops:0)<<",\\"gpu_frames\\":"<<gpu_frames<<",\\"inter\\":";')
 return s
edit("native/modules/codec-av1/integration/r7_cli/main.cpp","d9f0e50e8bf109158427fd36a1e658a4518aa759771c82b28036da1c4e9b8a42",cli)
print("EXPLICIT_CPU_I_GPU_P_SOURCE_READY")

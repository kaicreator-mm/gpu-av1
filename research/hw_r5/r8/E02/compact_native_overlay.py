"""Materialize isolated compact native candidate from exact inherited blobs.
No shared tracked provider writes; output source overlay is explicitly research-only.
"""
from pathlib import Path
import hashlib,sys,json

BASE={
"native/modules/codec-av1/physical/include/gav1/fused_numeric_dispatch.hpp":"d0ca37b063c6d370349a8ed1f8ace5ec4cd9cde4",
"native/modules/codec-av1/physical/include/gav1/fused_numeric_launch.hpp":"a70b05264703298448bf75bb102ce17bd72e4e0f",
"native/modules/codec-av1/physical/include/gav1/resident_numeric.hpp":"6223427f574cabb35aad864efb42b4412099ebd9",
"native/modules/codec-av1/physical/src/resident_numeric.cpp":"d343986a84153b7082b2ebca282842feb762e765",
"native/modules/codec-av1/integration/r7_cli/main.cpp":"eb2045ec8f98d30d6c2a63c05da366d36cb3ad5a",
}
def blob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def change(s,a,b,count=1):
    if s.count(a)!=count:raise ValueError("source anchor drift: "+a[:100]+" count="+str(s.count(a)))
    return s.replace(a,b)
def apply(root):
    staged={}
    for p,h in BASE.items():
        data=(root/p).read_bytes()
        if blob(data)!=h:raise ValueError("base identity "+p)
        staged[p]=data.decode()
    for p,s in staged.items():
        name=Path(p).name
        if name=="fused_numeric_dispatch.hpp":
            s=change(s,"unsigned max_regions=560){","unsigned max_regions=560,bool compact=false){")
            s=change(s,"x.count>140||x.reserved||x.count>","x.count>140||x.count>")
            s=change(s,"  if(kind==FusedNumericKind::intra){","  const bool reduced=compact&&kind!=FusedNumericKind::intra;\n  if(reduced?(x.reserved%4||x.reserved<uint64_t(x.count)*(116+2*256)||x.reserved>uint64_t(x.count)*(116+2*4096)):x.reserved!=0)throw std::invalid_argument(\"fused compact output extent\");\n  if(kind==FusedNumericKind::intra){")
            s=change(s,"add(x.output,uint64_t(x.count)*(116+4*4096),true);","add(x.output,reduced?x.reserved:uint64_t(x.count)*(116+4*4096),true);")
        elif name=="fused_numeric_launch.hpp":
            s=change(s,"unsigned max_regions=560){","unsigned max_regions=560,bool compact=false){")
            s=change(s,"make_fused_numeric_plan(kind,jobs,max_regions)","make_fused_numeric_plan(kind,jobs,max_regions,compact)")
            s=change(s,"uint64_t(x.count)*(intra?324:116+4*4096)","(compact&&!intra?x.reserved:uint64_t(x.count)*(intra?324:116+4*4096))")
        elif name=="resident_numeric.hpp":
            s=change(s,"FusionTuning tuning={});","FusionTuning tuning={},bool compact_return=false);")
        elif name=="resident_numeric.cpp":
            s=change(s,"const bool async_stages,resident_input;","const bool async_stages,resident_input,compact_return;")
            s=change(s,"bool resident_mode,FusionTuning requested):","bool resident_mode,FusionTuning requested,bool compact):")
            s=change(s,"resident_input(resident_mode),tuning(","resident_input(resident_mode),compact_return(compact),tuning(")
            s=change(s,'  need(!resident_input||event_mode,"resident ingress requires event groups");','  need(!resident_input||event_mode,"resident ingress requires event groups");\n  need(!compact_return||(event_mode&&!resident_input),"compact return admission");')
            s=change(s,'function("fused_chain_rd_pack",128)','function(compact_return?"fused_chain_rd_pack_compact":"fused_chain_rd_pack",128)')
            s=change(s,"slot.stream,slot.event,limit*cap);","slot.stream,slot.event,limit*cap,compact_return);")
            s=change(s,"bool resident_mode,FusionTuning tuning):impl_","bool resident_mode,FusionTuning tuning,bool compact):impl_")
            s=change(s,"event_mode,resident_mode,tuning)){}","event_mode,resident_mode,tuning,compact)){}")
            s=change(s,"job.output=dst;job.count=n;","job.output=dst;job.count=n;\n      if(!s.intra&&s.shared->impl_->compact_return)job.reserved=staged.size();")
            s=change(s,"   unsigned n=regions.size();std::vector<Region> desc;","   const bool compact=!intra&&shared&&shared->impl_->compact_return;\n   unsigned n=regions.size();std::vector<Region> desc;")
            s=change(s,"ob+=intra?intra_bytes:116+4*r.size*r.size;","ob+=intra?intra_bytes:116+(compact?2:4)*r.size*r.size;")
            s=change(s,"k.precision=32;k.work_units=k.batch=n;","if(compact)k.protocol|=uint64_t(1)<<40;k.precision=32;k.work_units=k.batch=n;")
            s=change(s,"    auto append=[&](auto q,unsigned lane,int err){\n     auto* pixels=raw+116+lane*nn;\n     uint64_t sse=0;for(unsigned t=0;t<nn;++t){int x=int(pool[d.origin+(t/d.n)*d.stride+t%d.n])-pixels[t];sse+=x*x;}\n     need(sse==uint64_t(err),\"native candidate SSE\");\n     z.choices.push_back({q,std::vector<uint8_t>(pixels,pixels+nn),sse});\n    };",
"""    auto append=[&](auto q,unsigned lane,int err){
     std::vector<uint8_t> pixels(nn);
     if(compact&&(lane==0||lane==3)){
      static const auto levels=[]{
       auto t=native_numeric_tables();std::array<std::map<int,int>,3> result;
       for(unsigned shape=0;shape<3;++shape){auto* v=t.levels.data()+shape*4095;for(int i=0;i<v[0];++i)result[shape].emplace(v[2+2*i],v[1+2*i]);}
       return result;
      }();
      int delta=0;if(lane==0){const auto& l=levels[d.n==16?0:d.n==32?1:2];auto it=l.find(q[0]);need(it!=l.end(),"compact canonical level");delta=it->second;}
      for(unsigned t=0;t<nn;++t){const auto at=d.origin+(t/d.n)*d.stride+t%d.n;pixels[t]=uint8_t(std::clamp(int(pool[frame_bytes+at])+delta,0,255));}
     }else{
      const auto* p=raw+116+(compact?lane-1:lane)*nn;
      std::copy_n(p,nn,pixels.begin());
     }
     uint64_t sse=0;for(unsigned t=0;t<nn;++t){int x=int(pool[d.origin+(t/d.n)*d.stride+t%d.n])-pixels[t];sse+=x*x;}
     need(sse==uint64_t(err),"native candidate SSE");
     z.choices.push_back({q,std::move(pixels),sse});
    };""")
        elif name=="main.cpp":
            s=change(s,'        const bool long_physical=deep_physical||','        const bool compact_physical=argc==11&&std::string_view(argv[1])=="encode-numeric-gop-compact-stream";\n        const bool long_physical=compact_physical||deep_physical||')
            s=change(s,"gav1::FusionTuning{});","gav1::FusionTuning{},compact_physical);")
            s=change(s,'summary<<",\\"event_depth\\":"','summary<<",\\"compact_return\\":"<<(compact_physical?"true":"false")<<",\\"event_depth\\":"')
        staged[p]=s
    # Atomic replacement avoids changing hard-linked baseline files.
    for p,s in staged.items():
        path=root/p;tmp=path.with_suffix(path.suffix+".compact-tmp")
        tmp.write_text(s);tmp.replace(path)
    return {p:blob(s.encode()) for p,s in staged.items()}
if __name__=="__main__":
    print(json.dumps(apply(Path(sys.argv[1])),sort_keys=True))

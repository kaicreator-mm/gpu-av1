"""Isolated native persistent frame session delta; no shared source modification."""
import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1])
BASE={
"native/modules/codec-av1/physical/src/resident_numeric.cpp":"f17e464a4780f2684631d102ae27cbbb4ef0365a",
"native/modules/codec-av1/physical/include/gav1/resident_numeric.hpp":"de89e6ca9f99071c25e65c63ccbb45a3ace48bc1",
"native/apps/r8_cli/continuous_numeric.hpp":"1ba1a6d17fc286a592f0ffd0ff5b6a55a144d149",
"native/modules/codec-av1/integration/r7_cli/main.cpp":"07c609a65f59f967c006fcb71abe251ced407246",
}
def blob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def change(s,a,b):
    if s.count(a)!=1:raise ValueError("source anchor drift "+a[:100]+" count="+str(s.count(a)))
    return s.replace(a,b)
staged={}
for p,h in BASE.items():
    b=(root/p).read_bytes()
    if blob(b)!=h:raise ValueError("base identity "+p)
    s=b.decode()
    if p.endswith("resident_numeric.hpp"):
        s=change(s," ResidentNumericStats begin_inter("," void advance_compact_frame();\n ResidentNumericStats begin_inter(")
    elif p.endswith("resident_numeric.cpp"):
        s=change(s," ResidentNumericStats begin_inter(unsigned w,",""" // All generated batches have terminal reader proof. Retain only the
 // allocated slot-4 backing, never its old contents or replica authority.
 void advance_compact_frame(){
  need(shared&&shared->impl_->compact_return&&!early_input&&borrowed_assets&&!closed&&!poisoned&&!shared->failed()&&!active&&ready&&stat.batches&&owner==std::this_thread::get_id()&&sched_getcpu()==cpu&&backing->idle()&&inter_prepare_fn,"compact frame advance scope");
  try{
   need(sync(),"compact frame quiescence");
   pool.clear();frame_bytes=table_offset=basis_offset=norm_offset=0;
   base={};stride={};rows={};ready=false;stat={};
   intra=false;strategy=ResidentNumericStrategy::reference;operation=sid;prepare_fn=inter_prepare_fn;
  }catch(...){poisoned=true;close();throw;}
 }
 ResidentNumericStats begin_inter(unsigned w,""")
        s=change(s,"ResidentNumericStats ResidentNumericSession::begin_inter(","void ResidentNumericSession::advance_compact_frame(){impl_->advance_compact_frame();}\nResidentNumericStats ResidentNumericSession::begin_inter(")
    elif p.endswith("continuous_numeric.hpp"):
        s=change(s,"unsigned sessions{},closed{};","unsigned sessions{},closed{},physical_closes{},advances{};")
        s=change(s,"FrameReader read,FrameSink sink,bool diagnostics=true){","FrameReader read,FrameSink sink,bool diagnostics=true,bool persistent=false){")
        s=change(s,'require(!session&&r.closed==i&&!context->failed(),"continuous session predecessor");','require(bool(session)==(persistent&&i>0)&&r.closed==i&&!context->failed(),"continuous session predecessor");')
        s=change(s,"                session=std::make_unique<ResidentNumericSession>(cubin,host,profile,\n                    intra_frame?ResidentNumericStrategy::intra_anchor_analysis:ResidentNumericStrategy::reference,context);\n                ++r.sessions;return raw;","                if(!session){session=std::make_unique<ResidentNumericSession>(cubin,host,profile,\n                    intra_frame?ResidentNumericStrategy::intra_anchor_analysis:ResidentNumericStrategy::reference,context);++r.sessions;}\n                return raw;")
        s=change(s,'require(session&&bound&&!session->failed()&&session->close(),"continuous session retirement");','require(session&&bound&&!session->failed(),"continuous session retirement");')
        s=change(s,"(intra_frame?r.key:r.inter).add(s);session.reset();++r.closed;","(intra_frame?r.key:r.inter).add(s);\n                if(persistent&&i+1<count){session->advance_compact_frame();++r.advances;}\n                else{require(session->close(),\"continuous physical close\");session.reset();++r.physical_closes;}\n                ++r.closed;")
        s=change(s,"!session&&r.closed==r.sessions&&r.sessions==count&&r.key.batches&&","!session&&r.closed==count&&r.sessions==(persistent?1u:count)&&r.physical_closes==r.sessions&&r.advances==count-r.sessions&&r.key.batches&&")
    elif p.endswith("main.cpp"):
        s=change(s,"gav1::cli::ContinuousNumericReceipt* physical_receipt=nullptr){","gav1::cli::ContinuousNumericReceipt* physical_receipt=nullptr,bool persistent=false){")
        s=change(s,"context,read,sink,false);","context,read,sink,false,persistent);")
        s=change(s,'const bool compact_physical=argc==11&&std::string_view(argv[1])=="encode-numeric-gop-compact-stream";','const bool persistent_physical=argc==11&&std::string_view(argv[1])=="encode-numeric-gop-persistent-stream";\n        const bool compact_physical=persistent_physical||(argc==11&&std::string_view(argv[1])=="encode-numeric-gop-compact-stream");')
        s=change(s,"long_physical?&receipts.at(begin/gop):nullptr);","long_physical?&receipts.at(begin/gop):nullptr,persistent_physical);")
        s=change(s,"gav1::cli::PhaseMetrics key_phase{},inter_phase{};","gav1::cli::PhaseMetrics key_phase{},inter_phase{};uint64_t sessions=0,physical_closes=0,advances=0;")
        s=change(s,"closed+=r.closed;uploads+=","closed+=r.closed;sessions+=r.sessions;physical_closes+=r.physical_closes;advances+=r.advances;uploads+=")
        s=change(s,"need(closed==frames&&uploads==frames&&","need(closed==frames&&uploads==frames&&sessions==(persistent_physical?gops:frames)&&physical_closes==sessions&&advances==frames-sessions&&")
        s=change(s,'summary<<"{\\"sessions\\":"<<closed','summary<<"{\\"sessions\\":"<<sessions<<",\\"frames_retired\\":"<<closed<<",\\"physical_closes\\":"<<physical_closes<<",\\"frame_advances\\":"<<advances<<",\\"persistent_frame_session\\":"<<(persistent_physical?"true":"false")')
    staged[p]=s
for p,s in staged.items():
    path=root/p;tmp=path.with_suffix(path.suffix+".persist-tmp");tmp.write_text(s);tmp.replace(path)
print(json.dumps({p:blob(s.encode()) for p,s in staged.items()},sort_keys=True))

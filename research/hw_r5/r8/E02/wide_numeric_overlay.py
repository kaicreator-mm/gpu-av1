"""Isolated eight-SB native numeric window; preserve ordered causal RD commits."""
import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1])
BASE={
"native/src/key_encoder.cpp":"b052b861a9a43c7731c3f9fac326556d98b194af",
"native/apps/r8_cli/continuous_reference.hpp":"607422b0752c4c859ec8a485607a57c310c32640",
"native/apps/r8_cli/continuous_numeric.hpp":"ee1e4fa392a8862af075fe2b7b0116a3c3887270",
"native/modules/codec-av1/physical/src/resident_numeric.cpp":"c38b8a456096d298c7ce89bc8f4f9c96db13ea65",
"native/modules/codec-av1/physical/include/gav1/fused_numeric_dispatch.hpp":"f70d16f34e990f044276e8e339c3ae05b0790c72",
"native/modules/codec-av1/integration/r7_cli/main.cpp":"c35dfcdcca59f748922c690d7ab10d9e94225d22",
}
def blob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def change(s,a,b):
    if s.count(a)!=1:raise ValueError("anchor drift "+a[:100]+" count="+str(s.count(a)))
    return s.replace(a,b)
staged={}
for p,h in BASE.items():
    b=(root/p).read_bytes()
    if blob(b)!=h:raise ValueError("base identity "+p)
    s=b.decode()
    if p.endswith("key_encoder.cpp"):
        s=change(s,"(numeric_window==2||numeric_window==4)","(numeric_window==2||numeric_window==4||(numeric_batch&&numeric_window==8))")
        s=change(s,"std::array<std::unique_ptr<PreparedSB>,4> data;","std::array<std::unique_ptr<PreparedSB>,8> data;")
        s=change(s,"std::array<std::unique_ptr<SelectedInter>,4> selected;","std::array<std::unique_ptr<SelectedInter>,8> selected;")
        s=change(s,"std::array<bool,4> ready{},done{};","std::array<bool,8> ready{},done{};")
        s=change(s,"std::array<std::vector<WorkKey>,4> keys;","std::array<std::vector<WorkKey>,8> keys;")
    elif p.endswith("continuous_reference.hpp"):
        s=change(s,"(group==2||group==4)","(group==2||group==4||(numeric&&group==8))")
    elif p.endswith("continuous_numeric.hpp"):
        s=change(s,"bool persistent=false){","bool persistent=false,unsigned group=4){")
        s=change(s,"    require(bool(read)&&bool(sink),","    require(group==4||(persistent&&group==8),\"wide numeric group scope\");\n    require(bool(read)&&bool(sink),")
        s=change(s,"}, {},4,numeric,intra," if "}, {},4,numeric,intra," in s else "},{},4,numeric,intra,","},{},group,numeric,intra,")
    elif p.endswith("resident_numeric.cpp"):
        # All existing resource checks remain. Increase only the maximum
        # compact regional extent; normal/intra requests retain cap 140.
        s=change(s,"constexpr unsigned cap=140;","constexpr unsigned cap=280;")
        s=change(s,"regions.size()<=cap,\"actual native numeric scope\"","regions.size()<=(!intra&&shared&&shared->impl_->compact_return?cap:140),\"actual native numeric scope\"")
        # Compact output allocation size need not reserve four planes.
        # Keep historical full slot size for noncompact modes.
        s=change(s,"const auto frame_capacity=early_input?1:borrowed_assets?2*plane_cap:pool_cap;","const auto frame_capacity=early_input?1:borrowed_assets?2*plane_cap:pool_cap;\n   const auto result_capacity=shared&&shared->impl_->compact_return?uint64_t(cap)*(116+2*4096):output_cap;")
        s=change(s,"{Location::pinned,output_cap},{Location::device,input_cap},{Location::device,output_cap}","{Location::pinned,result_capacity},{Location::device,input_cap},{Location::device,result_capacity}")
    elif p.endswith("fused_numeric_dispatch.hpp"):
        s=change(s,"x.count>140","x.count>(compact&&kind!=FusedNumericKind::intra?280u:140u)")
    elif p.endswith("main.cpp"):
        s=change(s,"bool persistent=false){","bool persistent=false,unsigned group=4){")
        s=change(s,"context,read,sink,false,persistent);","context,read,sink,false,persistent,group);")
        s=change(s,'const bool persistent_physical=argc==11&&std::string_view(argv[1])=="encode-numeric-gop-persistent-stream";','const bool wide_physical=argc==11&&std::string_view(argv[1])=="encode-numeric-gop-wide-stream";\n        const bool persistent_physical=wide_physical||(argc==11&&std::string_view(argv[1])=="encode-numeric-gop-persistent-stream");')
        s=change(s,"nullptr,persistent_physical);","nullptr,persistent_physical,wide_physical?8u:4u);")
        s=change(s,'summary<<"{\\"sessions\\":"<<sessions','summary<<"{\\"numeric_group_sb\\":"<<(wide_physical?8:4)<<",\\"sessions\\":"<<sessions')
    staged[p]=s
for p,s in staged.items():
    path=root/p;tmp=path.with_suffix(path.suffix+".wide-tmp");tmp.write_text(s);tmp.replace(path)
print(json.dumps({p:blob(s.encode()) for p,s in staged.items()},sort_keys=True))

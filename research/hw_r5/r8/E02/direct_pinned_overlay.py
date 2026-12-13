"""Consume compact DMA result directly under the generated CPU reader proof.
The pinned output lease is still live during decoding; no pointer escapes.
"""
import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1])
p=root/"native/modules/codec-av1/physical/src/resident_numeric.cpp"
base=p.read_bytes()
def blob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
if blob(base)!="135dc19c197c41b60744886c68e5af45a227c275":raise ValueError("wide provider identity")
s=base.decode()
def change(a,b):
    global s
    if s.count(a)!=1:raise ValueError("anchor drift "+a[:90])
    s=s.replace(a,b)
# Publication already has CPU reader authority and terminal DMA proof.
# Move the existing exact decoder before its output lease is retired.
start=s.index("   std::vector<NativeNumeric> values;values.reserve(n);")
end=s.index("   ready=true;stat.peak_stage_pending=",start)
decoder=s[start:end]
decoder=decoder.replace("b.staged.data()+offsets[j]","published_bytes+offsets[j]")
decoder=decoder.replace("   for(unsigned j=0;j<n;++j){","   auto decode=[&](const uint8_t* published_bytes){\n   need(published_bytes!=nullptr,\"numeric publication bytes\");\n   for(unsigned j=0;j<n;++j){",1)
decoder+="   };\n"
s=s[:start]+s[end:]
change("   Batch b(*this,next++,std::move(wire),ob,n,fault);",decoder+"   Batch b(*this,next++,std::move(wire),ob,n,fault,decode);")
change("std::vector<uint8_t> wire,staged;unsigned n;","std::vector<uint8_t> wire;size_t output_bytes;std::function<void(const uint8_t*)> consume;unsigned n;")
change("unsigned count,bool inject):s(p),","unsigned count,bool inject,std::function<void(const uint8_t*)> reader):s(p),")
change("staged(bytes),n(count)","output_bytes(bytes),consume(std::move(reader)),n(count)")
s=s.replace("staged.size()","output_bytes")
change("std::memcpy(staged.data(),live.at({out,1}).v.host,output_bytes);++published;","need(bool(consume),\"numeric output reader\");consume(static_cast<const uint8_t*>(live.at({out,1}).v.host));++published;")
if "staged" in s:raise ValueError("unremoved staging reference")
tmp=p.with_suffix(".cpp.direct-tmp");tmp.write_text(s);tmp.replace(p)
# explicit separate command, identical 8-SB algorithm and GPU kernels
p=root/"native/modules/codec-av1/integration/r7_cli/main.cpp"
b=p.read_bytes()
if blob(b)!="db71e81a6a0ac93a8ed90d84699c3907d7817b69":raise ValueError("wide cli identity")
s=b.decode()
a='summary<<"{\\"numeric_group_sb\\":"'
if s.count(a)!=1:raise ValueError("metrics anchor")
s=s.replace(a,'summary<<"{\\"direct_pinned_publication\\":true,\\"numeric_group_sb\\":"')
tmp=p.with_suffix(".cpp.direct-tmp");tmp.write_text(s);tmp.replace(p)
print(json.dumps({"provider":blob((root/"native/modules/codec-av1/physical/src/resident_numeric.cpp").read_bytes()),"cli":blob(p.read_bytes())}))

"""F03 extended-Q resident route stage3, limited to existing intra coverage.
Keep Q208 legacy cubin/ABI and rate constraints. No formal authority.
"""
import pathlib,hashlib,sys,shutil,importlib.util
src,dst,old,compact,out=map(pathlib.Path,sys.argv[1:])
assert not dst.exists() and not out.exists()
shutil.copytree(src,dst,symlinks=True)
def one(s,a,b):
 assert s.count(a)==1,(a,s.count(a));return s.replace(a,b,1)
def edit(name,fn,pin=None):
 p=dst/name
 if pin:assert hashlib.sha256(p.read_bytes()).hexdigest()==pin,name
 p.write_text(fn(p.read_text()))
def launch(s):
 s=one(s,"unsigned max_regions=560,bool compact=false){","unsigned max_regions=560,bool compact=false,unsigned qindex=208){")
 s=one(s,"launch(fn.inverse,2*n,64,args);","if(qindex==208)launch(fn.inverse,2*n,64,args);else{void* qargs[]{&dj,&db,&count,&qindex};launch(fn.inverse,2*n,64,qargs);}")
 return s
edit("native/modules/codec-av1/physical/include/gav1/fused_numeric_launch.hpp",launch,"ea8d25e704c98682134261e2b9406a8386a0cc558137279a5e6778e5533695ff")
def resident(s):
 s=one(s,'#include "gav1/resident_numeric.hpp"','#include "gav1/resident_numeric.hpp"\n#include "gav1/native_quantizer.hpp"')
 s=one(s,'  need(lanes&&lanes<=16','  need(native_qindex()==208||(compact&&event_mode&&fused_mode&&native_qindex()>=128&&native_qindex()<=192),"extended Q resident coverage");\n  need(lanes&&lanes<=16')
 s=one(s,'function("fused_chain_inverse",64)','function(native_qindex()==208?"fused_chain_inverse":"fused_chain_inverse_q",64)')
 s=one(s,'slot.stream,slot.event,limit*cap,compact_return);','slot.stream,slot.event,limit*cap,compact_return,native_qindex());')
 return s
edit("native/modules/codec-av1/physical/src/resident_numeric.cpp",resident,"eff3ed45290eaf89b46da9f14609784b3e0e91a63fe83525f49fe1422d93dd9d")
def cli(s):
 s=one(s,'        if(explicit_q)gav1::set_native_qindex(number(argv[10]));','        const bool gpu_q=argc==12&&std::string_view(argv[1])=="encode-numeric-gop-wide-q-stream";\n        if(explicit_q||gpu_q)gav1::set_native_qindex(number(argv[gpu_q?11:10]));\n        if(gpu_q)need(gav1::native_qindex()>=128&&gav1::native_qindex()<=208,"extended Q GPU coverage");')
 s=one(s,'const bool wide_physical=argc==11&&std::string_view(argv[1])=="encode-numeric-gop-wide-stream";','const bool wide_physical=gpu_q||(argc==11&&std::string_view(argv[1])=="encode-numeric-gop-wide-stream");')
 return s
edit("native/modules/codec-av1/integration/r7_cli/main.cpp",cli,"186bcbcf6b4244fc694bb547124bb303ac1a6e1c6b94d41b0fea7e0164c98492")
# Diagnose real byte counts without increasing accepted bounds.
def packet(s):
 return one(s,'need(f.result.packet.size()<=cap,"packet cap");','if(f.result.packet.size()>cap)throw std::runtime_error("packet cap: q="+std::to_string(native_qindex())+" actual="+std::to_string(f.result.packet.size())+" cap="+std::to_string(cap));')
edit("native/src/key_encoder.cpp",packet)
p=old/"research/hw_r5/r4/V02"
paths=[old/"research/g06e/inverse.cu",old/"native/modules/codec-av1/physical/include/gav1/compact_inverse_wire.hpp",*[p/k for k in ("compact_inverse.cu","resident-prepare-sm70.cu","resident-chain-sm70.cu")],compact/"compact_chain_pack.cu"]
base=b"\n".join(x.read_bytes() for x in paths)
assert hashlib.sha256(base).hexdigest()=="ef01d50dad44fed13f81b9992f99c18488180fe93002f23ab73d1a6e9eee34ee"
s=base.decode()
s=one(s,"gav1::ProjectedInverseOutput* recon,ChainCandidate* meta,unsigned count){\n unsigned b=block","gav1::ProjectedInverseOutput* recon,ChainCandidate* meta,unsigned count,int qindex=208){\n unsigned b=block")
s=one(s,"ResidentInverseView view{n,208,int(d.id)","ResidentInverseView view{n,qindex,int(d.id)")
# Preserve original kernel and append Q-aware sibling using same body.
a=s.index('extern "C" __global__ void fused_chain_inverse(')
b=s.index("\n}",a)+2
wrapper=s[a:b]
wrapper=one(wrapper,"void fused_chain_inverse(","void fused_chain_inverse_q(")
wrapper=one(wrapper,"unsigned count){","unsigned count,unsigned qindex){")
wrapper=one(wrapper,"j.count);","j.count,int(qindex));")
s=s[:b]+"\n"+wrapper+s[b:]
out.with_suffix(".cu").write_text(s)
spec=importlib.util.spec_from_file_location("driver",old/"research/hw_r5/tasks/S05/device-chain/nvrtc_driver.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
out.write_bytes(m.compile_kernel(s.encode()))
print("EXTENDED_GPU_Q128_192_SOURCE_AND_CUBIN_READY")

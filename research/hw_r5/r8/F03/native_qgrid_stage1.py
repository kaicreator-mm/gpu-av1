"""F03 stage 1: generate immutable Q-grid tables and four normative CDF banks.
Exact source mirror; CPU declared route only. Production source unchanged.
"""
import hashlib,json,pathlib,re,sys,shutil
src,complete,assets,dst=map(pathlib.Path,sys.argv[1:])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(assets)=="0d8d97e084bdcdaafa7951b35761ab576bdcfede3dea6c14c86cd6e897f2da35"
assert not dst.exists()
shutil.copytree(src,dst,symlinks=True)
def edit(path,digest,fn):
 p=dst/path;assert sha(p)==digest,path;p.write_text(fn(p.read_text()))
def one(s,a,b):
 assert s.count(a)==1,(a,s.count(a));return s.replace(a,b,1)
grid=(8,32,56,80,104,128,152,176,192,208,232,252)
data=json.loads(assets.read_text());assert set(map(int,data))==set(grid)
out=["// F03 immutable numeric assets, Q208 uses original unchanged arrays."]
for q in grid:
 if q==208:continue
 for n in (16,32,64):
  t=data[str(q)]["tables"][str(n)]
  for name,kind,k,count in (("levels","int","levels",2047),("basis","int","bases",15*n*n),("norm","int64_t","norms",15)):
   vals=t[k];assert len(vals)==count
   out.append(f"static constexpr {kind} {name}_{q}_{n}[]={{")
   for i in range(0,len(vals),32):out.append(",".join(map(str,vals[i:i+32]))+",")
   out.append("};")
out.append("static Tables selected_tables(int q,int n){")
for q in grid:
 for n in (16,32,64):
  suffix=str(n) if q==208 else f"_{q}_{n}"
  out.append(f"if(q=={q}&&n=={n})return {{levels{suffix},basis{suffix},norm{suffix}}};")
out.append('throw std::runtime_error("Q/TX scope");}')
out.append("static double selected_lambda(int q){switch(q){")
for q in grid:out.append(f"case {q}:return {float(data[str(q)]['lambda_rd']).hex()};")
out.append('default:throw std::runtime_error("Q scope");}}')
(dst/"native/src/r8_qgrid_assets.inc").write_text("\n".join(out)+"\n")
# Reuse exact inherited reference profile generator and normative context banks.
sys.path[:0]=[str(complete/"research/hw_r3"),str(complete/"research/g06i"),str(complete/"native/modules/codec-av1/integration")]
from test_native_rate import profile,compile_profile,ap,ac
from wide_quantizer import assets as cdf_assets
banks=cdf_assets()["contexts"]
oldac,oldT=ac.CDF,ap.T
original=(dst/"native/src/key_profiles.inc").read_text()
for context in range(4):
 ac.CDF={**oldac,**banks[str(context)]["ac"]};ap.C=ac.CDF;ap.T={**oldT,**banks[str(context)]["partition"]}
 rows=[];values=[];records=[]
 for family,(tx,p,split,skips) in enumerate(((64,0,False,[0]),(32,0,False,[0]),(32,1,False,[7,8,9]),(16,1,False,[7,8,9]),(32,0,True,list(range(1,7))),(32,0,False,[0]),(32,0,True,list(range(1,7))),(16,0,True,list(range(1,7))))):
  for skip in skips:
   for sign in range(3):
    if family==7:
     t=ap.T
     prof=dict(size=16,skip_ctx=skip,skip_cdf=t["y16_sub_skip"][str(skip)],sign_ctx=sign,eob=t["y16_eob"],extra=t["y16_extra"],base_eob=t["y16_base_eob"],base=t["y16_base"],br=t["y16_br"],offset=t["offset16"],tx_type_cdf=t["inter_tx16"])
    else:prof=ap.profile(tx,p,[(0,0)],[(0,0)],family>=5)
    prof["skip_ctx"]=skip;prof["sign_ctx"]=sign
    if split and family!=7:prof["skip_cdf"]=ap.T["y32_sub_skip"][str(skip)]
    elif p:prof["skip_cdf"]=ap.T["uv16_skip"][str(skip)] if tx==16 else ac.CDF["txb_skip"]["uv_ctx"+str(skip)]
    z=compile_profile(profile(p,prof));offset=len(rows);start=len(values)
    for f in range(12):
     for c in range(42):
      e=z.entry[f][c]
      if e.count:rows.append((f,c,e.offset,e.count))
    values.extend(z.widths[:z.width_count]);records.append((family,skip,sign,z.inter,offset,len(rows)-offset,start,z.width_count))
 lines=["// Generated from pinned normative reference CDF assets; do not edit.","static constexpr uint16_t widths[]={"]
 for i in range(0,len(values),24):lines.append(",".join(map(str,values[i:i+24]))+",")
 lines+=["};","static constexpr Row rows[]={"]+["{"+",".join(map(str,r))+"}," for r in rows]+["};","static constexpr Record records[]={"]+["{"+",".join(map(str,r))+"}," for r in records]+["};"]
 content="\n".join(lines)+"\n"
 if context==3:assert content==original,"Q context3 exact export mismatch"
 else:(dst/f"native/src/r8_qcontext{context}.inc").write_text(content)
 print("CDF_BANK",context,len(records),len(rows),len(values))
ac.CDF=oldac;ap.C=oldac;ap.T=oldT
# Process-wide immutable quantizer configured once, before workers/context.
(dst/"native/include/gav1/native_quantizer.hpp").write_text('''#pragma once
#include <stdexcept>
namespace gav1 {
inline unsigned native_qindex=208;
inline bool native_q_locked=false;
inline void set_native_qindex(unsigned q){
 if(native_q_locked)throw std::runtime_error("quantizer already configured");
 switch(q){case 8:case 32:case 56:case 80:case 104:case 128:case 152:case 176:case 192:case 208:case 232:case 252:break;default:throw std::runtime_error("unsupported native Q");}
 native_qindex=q;native_q_locked=true;
}
inline unsigned native_qcontext(){return native_qindex<=20?0:native_qindex<=60?1:native_qindex<=120?2:3;}
}
''')
def key(s):
 s=one(s,'#include "gav1/key_encoder.hpp"','#include "gav1/key_encoder.hpp"\n#include "gav1/native_quantizer.hpp"')
 s=one(s,'Tables tables(int n){if(n==16)return {levels16,basis16,norm16};if(n==32)return {levels32,basis32,norm32};need(n==64,"TX size");return {levels64,basis64,norm64};}','#include "r8_qgrid_assets.inc"\nTables tables(int n){return selected_tables(native_qindex,n);}')
 # score declaration precedes generated table functions
 s=one(s,'auto score(const Candidate& c){','double selected_lambda(int q);\nauto score(const Candidate& c){')
 s=s.replace('lambda_rd*','selected_lambda(native_qindex)*')
 s=s.replace('in[1]=208;','in[1]=native_qindex;').replace('{n,208,0,intra,q}','{n,int(native_qindex),0,intra,q}').replace('{8,208}','{8,native_qindex}').replace('b.add(8,208);','b.add(8,native_qindex);')
 # Maintain existing bounded packet limits, fail closed rather than widen.
 return s
# static forward declaration matches generated definition
def key2(s):return key(s).replace('double selected_lambda(int q);','static double selected_lambda(int q);')
edit("native/src/key_encoder.cpp","cc40afe54db12f06e428ed667ac10c4e2d450bf9be4b4a705bbeb95edd80799b",key2)
def prof(s):
 s=one(s,'#include "gav1/key_profile.h"','#include "gav1/key_profile.h"\n#include "gav1/native_quantizer.hpp"')
 s=one(s,'#include "key_profiles.inc"','namespace c0 {\n#include "r8_qcontext0.inc"\n}\nnamespace c1 {\n#include "r8_qcontext1.inc"\n}\nnamespace c2 {\n#include "r8_qcontext2.inc"\n}\n#include "key_profiles.inc"')
 s=one(s,'const auto& profiles(){\n    static const auto p=[]{','template<class Records,class Rows,class Widths>\nauto make_profiles(const Records& records,const Rows& rows,const Widths& widths){\n    return [&]{')
 s=one(s,'    }();\n    return p;\n}', '''    }();
}
const auto& profiles(){
 static const auto p0=make_profiles(c0::records,c0::rows,c0::widths);
 static const auto p1=make_profiles(c1::records,c1::rows,c1::widths);
 static const auto p2=make_profiles(c2::records,c2::rows,c2::widths);
 static const auto p3=make_profiles(records,rows,widths);
 switch(gav1::native_qcontext()){case 0:return p0;case 1:return p1;case 2:return p2;default:return p3;}
}''')
 # std::size(records) is not constexpr for function parameter: derive extent
 s=s.replace('std::array<gav1_rate_profile,std::size(records)>','std::array<gav1_rate_profile,std::extent_v<Records>>')
 s=one(s,'#include <iterator>','#include <iterator>\n#include <type_traits>')
 return s
edit("native/src/key_profile.cpp","7352f9707c35e6cdef2d6042e15c84697bfc3b36af48480662b6acb44c8f15d7",prof)
def cli(s):
 s=one(s,'        const bool deep_physical=','        const bool explicit_q=argc==11&&std::string_view(argv[1])=="encode-declared-gop-q-stream";\n        if(explicit_q)gav1::set_native_qindex(number(argv[10]));\n        const bool deep_physical=')
 s=one(s,'const bool long_declared=long_physical||','const bool long_declared=explicit_q||long_physical||')
 s=one(s,'qindex=208 lanes=','qindex="<<gav1::native_qindex<<" lanes=')
 return '#include "gav1/native_quantizer.hpp"\n'+s
edit("native/modules/codec-av1/integration/r7_cli/main.cpp","679df931ebe3e5efaeda3b5ab802c83adee513bf641540836b16beb81e0e4d04",cli)
print("CPU_QGRID_OVERLAY_READY; GPU extended-Q not admitted")

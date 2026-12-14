"""F03 stage2: canonical Q state in gav1_data, including shared-library visibility.
Repair stage1 low-Q entropy mismatch; retain existing packet and ratio gates.
"""
import pathlib,hashlib,sys,shutil
src,dst=map(pathlib.Path,sys.argv[1:]);assert not dst.exists()
shutil.copytree(src,dst,symlinks=True)
def one(s,a,b):
 assert s.count(a)==1,(a,s.count(a));return s.replace(a,b,1)
p=dst/"native/include/gav1/native_quantizer.hpp"
s=p.read_text();assert "inline unsigned native_qindex=208;" in s
p.write_text('''#pragma once
#include "gav1/key_profile.h"
#include <stdexcept>
extern "C" GAV1_API gav1_status gav1_set_native_qindex(unsigned q);
extern "C" GAV1_API unsigned gav1_get_native_qindex(void);
namespace gav1 {
inline unsigned native_qindex(){return gav1_get_native_qindex();}
inline void set_native_qindex(unsigned q){
 if(gav1_set_native_qindex(q)!=GAV1_OK)throw std::runtime_error("unsupported or already configured native Q");
}
inline unsigned native_qcontext(){const auto q=native_qindex();return q<=20?0:q<=60?1:q<=120?2:3;}
}
''')
p=dst/"native/src/key_profile.cpp";s=p.read_text()
s=one(s,'namespace {\nstruct Row', '''namespace {
unsigned configured_q=208;
bool configured=false;
struct Row''')
s+= '''
extern "C" gav1_status gav1_set_native_qindex(unsigned q){
    if(configured)return GAV1_INVALID;
    switch(q){case 8:case 32:case 56:case 80:case 104:case 128:case 152:case 176:case 192:case 208:case 232:case 252:break;default:return GAV1_INVALID;}
    configured_q=q;configured=true;return GAV1_OK;
}
extern "C" unsigned gav1_get_native_qindex(void){return configured_q;}
'''
p.write_text(s)
# The only write is the pre-worker CLI configuration; all consumers query
# the single shared-library state. No per-thread/process competing banks.
for path in ("native/src/key_encoder.cpp","native/modules/codec-av1/integration/r7_cli/main.cpp"):
 p=dst/path;s=p.read_text()
 import re
 s=re.sub(r'\bnative_qindex\b(?!\s*\()', 'native_qindex()',s)
 p.write_text(s)
p=dst/"native/src/inter_controller.inc";s=p.read_text()
assert s.count("lambda_rd*")==4
p.write_text(s.replace("lambda_rd*","selected_lambda(native_qindex())*"))
print("CANONICAL_SHARED_Q_STATE_READY")

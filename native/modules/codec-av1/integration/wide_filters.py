"""D01 fixed visible-1080p deblock/CDEF candidate.

Reuse the accepted integer arithmetic. No restoration syntax, default promotion or decoder-conformance claim.
"""
import ctypes as C
import hashlib
from pathlib import Path
from schedule_portfolio import need, identity
from stream_output import digest_file

W,H=1920,1080
FRAME=W*H*3//2
PADDED=W*1088*3//2
SB_COUNT=30*17
SKIP_COUNT=60*34
LEVELS=(8,8,4,4,0)
CDEF=(4,4,1,3,1)
PINS={'analysis.cpp':'92e9f51bd191db7e024c5d3432995442a557092d',
      'deblock.h':'3294d0d091e82f48005bf8342d206aba360eec1f',
      'cdef.h':'72cf9601cc52809d7d77ba52b2cc25ec18984439'}


def sha(b):return hashlib.sha256(b).hexdigest()


def generate(source,out):
    """Isolate the exact accepted CPU arithmetic and specialize two guards."""
    source=Path(source);out=Path(out)
    files={n:(source/n).read_bytes() for n in PINS}
    for n,b in files.items():
        need(hashlib.sha1(('blob %d'%len(b)).encode()+b'\0'+b).hexdigest()==PINS[n],'filter source drift: '+n)
    s=files['analysis.cpp'].decode()
    start=s.index('#include "deblock.h"')
    end=s.index('// Restricted Wiener restoration',start)
    s=s[start:end]
    def change(a,b):
        nonlocal s
        need(s.count(a)==1,'filter source anchor: '+a);s=s.replace(a,b)
    change('(h%64&&splits[i])','(h%64&&i>=(h/64)*(w/64)&&splits[i])')
    # Retain the full existing geometry check but add visible 1080 for CDEF.
    change('(w==1920&&h==1088))||','(w==1920&&(h==1080||h==1088)))||')
    change('count!=(w/32)*(h/32)','count!=(w/32)*((h+31)/32)')
    s='#include <algorithm>\n#include <cstdint>\n'+s
    s+='\nextern "C" uint64_t r5_wide_filter_profile() noexcept {return 3110400;}\n'
    out.mkdir(exist_ok=False)
    for n in ('deblock.h','cdef.h'):(out/n).write_bytes(files[n])
    (out/'wide_filter.cpp').write_text(s)
    return {n:digest_file(out/n) for n in ('deblock.h','cdef.h','wide_filter.cpp')}


def maps(ledger):
    blocks=ledger['blocks'];skip=ledger['skip_grid']
    need(type(blocks) is list and len(blocks)==SB_COUNT,'wide filter SB extent')
    flags=[]
    for i,b in enumerate(blocks):
        need(b['x']==i%30 and b['y']==i//30 and type(b['split']) is bool and
             (i<480 or not b['split']),'wide filter SB identity/partial split')
        flags.append(b['split'])
    need(type(skip) is list and len(skip)==SKIP_COUNT and all(type(x) is bool for x in skip),'wide filter skip extent')
    return bytes(flags),bytes(skip)


class VisibleFilters:
    levels=LEVELS
    cdef=CDEF
    def __init__(self,pin):
        need(type(pin) is dict and set(pin)=={'path','sha256'} and identity(pin['sha256'],64),'wide filter pin')
        self.path=Path(pin['path']);self.digest=pin['sha256']
        need(self.path.is_absolute() and self.path.resolve()==self.path,'wide filter path')
        self.check_identity()
        self.lib=C.CDLL(str(self.path))
        profile=self.lib.r5_wide_filter_profile;profile.argtypes=[];profile.restype=C.c_uint64
        need(profile()==FRAME,'wide filter ABI profile')
        P=C.c_void_p;I=C.c_int
        self.db=self.lib.deblock420;self.db.argtypes=[P,I,I,I,P,I,I,I,I];self.db.restype=I
        self.cf=self.lib.cdef420;self.cf.argtypes=[P,P,I,I,I,P,I,I,I,I,I,I];self.cf.restype=I

    def check_identity(self):
        need(digest_file(self.path)==self.digest,'wide filter library drift')

    def apply(self,shown,ledger):
        need(type(shown) is bytes and len(shown)==FRAME,'wide visible frame')
        flags,skip=maps(ledger)
        self.check_identity()
        buf=C.create_string_buffer(shown,FRAME)
        need(self.db(buf,FRAME,W,H,flags,len(flags),LEVELS[0],LEVELS[2],LEVELS[4])==0,'wide native deblock')
        db=buf.raw
        out=C.create_string_buffer(FRAME)
        need(self.cf(db,out,FRAME,W,H,skip,len(skip),*CDEF)==0,'wide native CDEF')
        result=out.raw
        return result,dict(provider='native-cpu-visible',levels=LEVELS,cdef=CDEF,
            stages=[dict(stage='deblock',input_sha256=sha(shown),output_sha256=sha(db)),
                    dict(stage='cdef',input_sha256=sha(db),output_sha256=sha(result))],
            split_map_sha256=sha(flags),skip_map_sha256=sha(skip),omitted=['restoration'])


def verify_filter_frames(rows):
    """Bind completed filter chain to the single codec-owned reference store."""
    need(type(rows) is list and 2<=len(rows)<=4,'wide filter receipt extent')
    provider=rows[0]['wide_filter']['provider']
    need(provider in ('native-cpu-visible','native-sm70-visible'),'wide filter provider')
    for i,row in enumerate(rows):
        need(row['index']==i,'wide filter frame index')
        f=row['wide_filter'];s=f['stages']
        need(f['provider']==provider and tuple(f['levels'])==LEVELS and tuple(f['cdef'])==CDEF and
             f['omitted']==['restoration'] and [v['stage'] for v in s]==['deblock','cdef'],'wide filter scope/order')
        need(all(identity(v[k],64) for v in s for k in ('input_sha256','output_sha256')) and
             s[0]['output_sha256']==s[1]['input_sha256'] and
             f['visible_sha256']==s[1]['output_sha256'] and f['published_sha256']==row['recon_sha256'],'wide filter publication chain')
        flags,skip=maps(row)
        need(f['split_map_sha256']==sha(flags) and f['skip_map_sha256']==sha(skip),'wide filter map proof')
        ref=row['rolling']['selected_index']
        if row['key']:need(ref is None,'wide key filter reference')
        else:
            need(type(ref) is int and 0<=ref<i and row['rolling']['reference_sha256']==rows[ref]['recon_sha256'],'wide filtered reference lineage')
    return dict(frames=len(rows),stages=2*len(rows),provider=provider,restoration=False)


if __name__=='__main__':
    import argparse,json
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();print(json.dumps(generate(a.source,a.out),sort_keys=True))

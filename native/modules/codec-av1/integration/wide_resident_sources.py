"""Generate the isolated 1080p resident build from exact accepted source.

The legacy physical provider is not edited. Only geometry, symbol identity,
window extent and edge constraints differ. Fail closed on upstream changes.
"""
import hashlib
from pathlib import Path
from schedule_portfolio import need

FRAME=1920*1088*3//2
WAVES=2430
PINS={
    'resident_projection.cpp':'0a25a92663075200f40d67020971aa8865176bf1',
    'resident_projection.cu':'ea074efde53ba4deac50c2a4006c73028c40666d',
    'resident_frame_window.hpp':'b88d70fe7d6868161182869f5e7bb54565c85b25',
    'resident_projection_session.cpp':'bf72162c78dde98f645aa1b3c1d2e90d61a48938',
    'resident-projection.cu':'a9eec05b657ccd629ddac49ff3c9b3ec710b49e3',
}

def blob(data):return hashlib.sha1(('blob %d'%len(data)).encode()+b'\0'+data).hexdigest()

def replace_one(s,a,b):
    need(s.count(a)==1,'resident geometry source anchor: '+a)
    return s.replace(a,b)

def generate(sources,out):
    need(set(sources)==set(PINS),'resident source inventory')
    for k,b in sources.items():need(blob(b)==PINS[k],'resident upstream drift: '+k)
    host=sources['resident_projection.cpp'].decode()
    host=replace_one(host,'frame=368640,cap=48','frame=3133440,cap=48')
    host=replace_one(host,'v.x+v.n<=640/scale&&v.y+v.n<=384/scale','v.x<=1920/scale-v.n&&v.y<=1088/scale-v.n')
    # Padding is legal only for zero motion. Full blocks may use subpel
    # interpolation at the visible boundary, never motion into padding.
    anchor='"descriptor extent");'
    host=replace_one(host,anchor,anchor+'\n        need(v.y+v.n<=1080/scale || (v.dx16==0&&v.dy16==0),"wide partial motion");')
    host=replace_one(host,'"r5_resident_prepare"','"r5_wide_resident_prepare"')
    header=sources['resident_frame_window.hpp'].decode()
    header=replace_one(header,'frame_bytes=368640, waves_per_frame=300','frame_bytes=3133440, waves_per_frame=2430')
    session=sources['resident_projection_session.cpp'].decode()
    session=replace_one(session,'v[0]==300&&v[1]>=300&&v[1]<=300*cap','v[0]==2430&&v[1]>=2430&&v[1]<=2430*cap')
    session+='\nextern "C" uint64_t r5_d01_resident_profile() noexcept {return 3133440;}\n'
    original=sources['resident_projection.cu'].decode()
    combined=sources['resident-projection.cu'].decode()
    need(combined.endswith(original),'resident kernel composition drift')
    kernel=replace_one(original,'r5_resident_prepare(','r5_wide_resident_prepare(')
    kernel=replace_one(kernel,'w=640/scale,h=384/scale','w=1920/scale,h=1080/scale')
    kernel=replace_one(kernel,'640*384:640*384*5/4','1920*1088:1920*1088*5/4')
    outputs={'resident_projection.cpp':host,'resident_frame_window.hpp':header,
             'resident_projection_session.cpp':session,'resident-projection.cu':combined[:-len(original)]+kernel}
    out=Path(out);out.mkdir(exist_ok=False)
    for n,s in outputs.items():
        with (out/n).open('x') as f:f.write(s)
    return {n:hashlib.sha256(s.encode()).hexdigest() for n,s in outputs.items()}

if __name__=='__main__':
    import argparse,json
    p=argparse.ArgumentParser();p.add_argument('--physical',type=Path,required=True);p.add_argument('--integration',type=Path,required=True);p.add_argument('--combined',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    inputs={n:((a.physical/n) if n in ('resident_projection.cpp','resident_projection.cu') else a.combined if n=='resident-projection.cu' else a.integration/n).read_bytes() for n in PINS}
    print(json.dumps(generate(inputs,a.out),sort_keys=True))

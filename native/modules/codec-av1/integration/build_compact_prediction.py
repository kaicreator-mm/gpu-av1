"""Build from the exact SM70 base and the B06-qualified NVRTC 12.9.86."""
import argparse,hashlib,subprocess,sys
from pathlib import Path
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for k in ('base','out','nvrtc','wrapper','inverse'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    if sha(a.base)!='f0ad49d4b7a3cbdf7479f2d09d60ba1997631f9e1d352393f56e8f2a0f4b3b42':raise ValueError('SM70 base drift')
    if sha(a.nvrtc)!='c3430e8b6b0d8d3a74f5f839118a85e13e3ad6e4d6203ea1b6a27a0c0b4fe10a':raise ValueError('B06 NVRTC pin drift')
    if a.out.exists():raise ValueError('output exists')
    src=a.out.with_suffix('.cu')
    with src.open('xb') as f:f.write(a.base.read_bytes()+b'\n'+Path(__file__).with_name('persistent_fractional_compact.cu').read_bytes())
    print('base',sha(a.base),'nvrtc',sha(a.nvrtc),'wrapper',sha(a.wrapper),'inverse',sha(a.inverse),'source',sha(src),flush=True)
    subprocess.run([sys.executable,str(a.wrapper),str(a.nvrtc),str(src),str(a.inverse),str(a.out)],check=True,timeout=120)
    print('cubin',sha(a.out),flush=True)
if __name__=='__main__':main()

"""Generate actual codec-table fixtures, without a CUDA context or encode.
Run after the current A01 measurement has terminated. Source pairs are real
video blocks, not claimed as actual closed-loop reconstruction traces.
"""
import argparse,hashlib,struct,random
from pathlib import Path
from backend import NativeCPU
def main():
    p=argparse.ArgumentParser();p.add_argument('--native',type=Path,required=True);p.add_argument('--source',type=Path,required=True);p.add_argument('--source-sha256',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    h=hashlib.file_digest(a.source.open('rb'),'sha256').hexdigest()
    if h!=a.source_sha256:raise ValueError('source pin')
    if a.out.exists():raise FileExistsError(a.out)
    width,height=1920,1080;frame=width*height*3//2
    with a.source.open('rb') as f:
        frames=[]
        for i in (0,1,119,120,239,240):
            f.seek(i*frame);v=f.read(width*height)
            if len(v)!=width*height:raise ValueError('frame extent')
            frames.append(v)
    native=NativeCPU(a.native,(640,384),max_frames=8,qindex=208,hardware_mode='reference')
    rng=random.Random(208)
    with a.out.open('xb') as f:
        f.write(b'ACBASIS1');f.write(struct.pack('<I',24))
        for q in (128,144,160,176,192,208,224,240):
            native.set_quantizer(q)
            for n in (16,32,64):
                basis,norm=native._small()[1] if n==16 else native.basis[n]
                levels=native._small()[0] if n==16 else native.levels[n]
                count=n*n;v=list(basis);m=list(norm);lv=list(levels)
                if len(v)!=15*count or len(m)!=15 or len(lv)!=2047:raise ValueError('table extent')
                if any(not -128<=x<=127 for x in v) or any(sum(x*x for x in v[k*count:(k+1)*count])!=m[k] or m[k]<=0 for k in range(15)):raise ValueError('table integrity')
                f.write(struct.pack('<III',q,n,64));f.write(struct.pack('<'+str(len(v))+'i',*v));f.write(struct.pack('<15q',*m))
                for j in range(64):
                    x=rng.randrange(width-n+1);y=rng.randrange(height-n+1)
                    a0=frames[j%len(frames)];b0=frames[(j+1)%len(frames)]
                    block=lambda z:b''.join(z[(y+k)*width+x:(y+k)*width+x+n] for k in range(n))
                    src,pred=block(a0),block(b0)
                    if j==0:src=bytes([255])*count;pred=bytes(count)
                    if j==1:src=bytes(count);pred=bytes([255])*count
                    if j==2:pred=src
                    delta=(sum(src)-sum(pred))/count
                    # Exact residual-level identities from the real quantizer.
                    choices=sorted(range(-1023,1024),key=lambda k:(abs(lv[k+1023]-delta),abs(k),k))[:5]
                    pairs=sorted({(lv[k+1023],k) for k in choices+[0]})
                    f.write(src);f.write(pred);f.write(struct.pack('<I',len(pairs)));f.write(struct.pack('<'+'ii'*len(pairs),*(x for pair in pairs for x in pair)))
    print('fixture_sha256',hashlib.file_digest(a.out.open('rb'),'sha256').hexdigest(),'source_sha256',h,'tables',24,'cases',1536)
if __name__=='__main__':main()

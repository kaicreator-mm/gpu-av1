"""Developer-only forced coefficient stream: external decoder validates all BR/Golomb boundaries."""
import dc_wire as m
import sys,struct,subprocess,json
from pathlib import Path
def recon(qs):
    # Since every completed plane block is uniform, exact neighbor sums reduce to its edge value.
    out=[]
    for p,n in enumerate((64,32,32)):
        a=[]
        for y in range(4):
            for x in range(3):
                sides=([a[(y-1)*3+x]] if y else [])+([a[-1]] if x else [])
                pred=(sum(sides)+len(sides)//2)//len(sides) if sides else 128
                a.append(m.clip(pred+m.dc(qs[y*3+x][p],n),0,255))
        out.append(b''.join(b''.join(bytes([a[y*3+x]])*n for x in range(3))*n for y in range(4)))
    return b''.join(out)
def main():
    p=Path(sys.argv[1]);p.mkdir(exist_ok=False)
    magnitudes=list(range(16))+[17,31,32,63,64,127,128,255,256,511,512,1022,1023]
    vals=[z for v in magnitudes for z in ([0] if not v else [-v,v])]
    vals+=(72-len(vals))*[0];assert len(vals)==72
    qs=[[vals[j:j+3] for j in range(i*36,(i+1)*36,3)] for i in range(2)]
    s,_=m.prior.seq();h,_=m.prior.header();ivf=struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',192,256,30,1,2,0);packets=[];related=[];ledgers=[];yuv=b''
    for i,q in enumerate(qs):
        t,l=m.entropy(q);r=recon(q);yuv+=r
        pkt=m.prior.obu(2,b'')+(s if not i else b'')+h+t;packets.append(pkt);related.append(len(h)+len(t));ivf+=struct.pack('<IQ',len(pkt),i)+pkt
        ledgers.append(dict(q=q,tile=l))
    lev=m.timing(packets,related)
    (p/'forced.ivf').write_bytes(ivf);(p/'forced.yuv').write_bytes(yuv);(p/'forced.json').write_text(json.dumps(dict(frames=ledgers,level=lev)))
    for dec in ('libaom-av1','libdav1d'):
        a=subprocess.run(['ffmpeg','-v','error','-c:v',dec,'-i',str(p/'forced.ivf'),'-f','rawvideo','-pix_fmt','yuv420p','-'],check=True,capture_output=True,timeout=15)
        assert a.stdout==yuv and not a.stderr
    print(json.dumps(dict(forced_coefficients=72,distinct_signed_levels=len(set(vals)),symbols=sum(len(l['tile']['symbols']) for l in ledgers),ivf_bytes=len(ivf),ivf_sha256=m.sha(ivf),recon_sha256=m.sha(yuv))))
    print('E02_FORCED_DUAL_DECODE_PASS')
if __name__=='__main__':main()

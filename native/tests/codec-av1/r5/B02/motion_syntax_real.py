"""Actual source-only GPU shortlist -> legal motion syntax. Diagnostic, not product."""
import argparse,hashlib,json,struct,subprocess,sys
from pathlib import Path
from collections import Counter
from unittest.mock import patch
def need(x,m):
    if not x:raise RuntimeError(m)
def sha(x):return hashlib.sha256(x).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for k in ("repo","input","shortlist","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--proposal-route",choices=("gpu-open","cpu-oracle"),required=True)
    a=p.parse_args();a.out.mkdir()
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,build
    from codec_aligned import codec,timing
    import adaptive_partition as ap,partition_mv as pm,subpel,deblock
    g=(640,384);w,h=g;f=w*h*3//2;n=w*h//256;q=208;raw=a.input.read_bytes();need(len(raw)==2*f,"pair extent")
    wire=a.shortlist.read_bytes();need(len(wire)==n*140,"shortlist extent")
    ints=list(struct.iter_unpack("<Iii",wire[:n*60]));halves=list(struct.iter_unpack("<IIii",wire[n*60:]))
    for k in range(n):need(ints[k*5+4][1:]==(0,0) and halves[k*5+4][2:]==(0,0),"explicit zero")
    lib,_,cubin=build(a.out/"legacy-build",False,False);need(cubin is None,"CPU syntax")
    levels=deblock.config(0,0,0);seq,_=codec.prior.seq(g,False,False)
    key,recon,_=ap.encode_frame(raw[:f],0,NativeCPU(lib,g,qindex=q,max_frames=4),g,intra_tx=True)
    hdr,_=codec.prior.header(q,levels,None,None,True);first=codec.prior.obu(2,b"")+seq+hdr+key
    chain=codec.inter.ReferenceChain(g);chain.publish(0,True,recon);ref=chain.get(1,chain.generation);need(ref==recon,"reference")
    source=raw[f:];rows=[];offered={};selected=set();counter=Counter()
    def votes(x,y,size,half):
        c=Counter()
        for by in range(y*2,y*2+size//16):
            for bx in range(x*2,x*2+size//16):
                k=by*(w//16)+bx
                for z in (halves if half else ints)[k*5:k*5+4]:
                    if z[0]==0xffffffff:continue
                    dx,dy=z[-2:];v=(dy*(4 if half else 8),dx*(4 if half else 8))
                    if v!=(0,0) and pm.legal(v,x,y,size,g,16,half):c[v]+=1
        return sorted(c,key=lambda v:(-c[v],abs(v[0])+abs(v[1]),v))[:4]
    def score(native,x,y,size,v):
        total=0
        for p in range(3):
            scale=1 if p==0 else 2;n=size//scale;pw=w//scale;off=(0,w*h,w*h*5//4)[p]
            pos=off+y*(32//scale)*pw+x*(32//scale)
            s=b"".join(source[pos+j*pw:pos+j*pw+n] for j in range(n))
            pred=native.predict_partition(ref,g,p,x,y,size,v) if any(z%16 for z in v) else ap.reference_prediction(ref,g,p,x*32//scale,y*32//scale,n,v)
            total+=native.byte_sse(n,s,bytes(pred))
        return total
    for route in ("native-cpu",a.proposal_route):
        native=NativeCPU(lib,g,qindex=q,max_frames=4)
        def pick(x,y,size,half):
            candidates=votes(x,y,size,half);counter["half" if half else "integer"]+=len(candidates)
            if not candidates:return (0,0)
            v=min(candidates,key=lambda v:(score(native,x,y,size,v),abs(v[0])+abs(v[1]),v));offered.setdefault((x,y,size),set()).add(v);return v
        def search(raw_arg,ref_arg,x,y,size,radius):
            need(raw_arg==source and ref_arg==ref and radius==16,"closed loop inputs")
            v=pick(x,y,size,False);return v,score(native,x,y,size,v)
        def refine(nat,raw_arg,ref_arg,geometry,x,y,size,seed,radius,*args):
            need(nat is native and raw_arg==source and ref_arg==ref and geometry==g,"closed loop refine")
            return pick(x,y,size,True)
        if route==a.proposal_route:
            with patch.object(native,"partition_search",search),patch.object(subpel,"refine_partition",refine):
                tile,y,l=ap.encode_frame(source,1,native,g,reference=ref,rd_zero=True,partition_motion=True,half=True)
        else:tile,y,l=ap.encode_frame(source,1,native,g,reference=ref,rd_zero=True,partition_motion=True,half=True)
        need(l["reference_sha256"]==sha(ref),"actual reconstructed reference")
        leaves=[leaf for b in l["blocks"] for leaf in b["leaves"]]
        moved=[leaf for leaf in leaves if leaf["mv"]!=[0,0]]
        if route==a.proposal_route:
            for leaf in moved:need(tuple(leaf["mv"]) in offered[(leaf["x"]//32,leaf["y"]//32,leaf["size"])],"selected source-only proposal")
        hdr2,_=codec.inter.inter_header(q,levels,False,None,None);second=codec.prior.obu(2,b"")+hdr2+tile
        timing(g,[first,second],[len(hdr)+len(key),len(hdr2)+len(tile)],[True,False])
        data=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",w,h,30,1,2,0)+b"".join(struct.pack("<IQ",len(p),i)+p for i,p in enumerate((first,second)))
        path=a.out/(route+".ivf");path.write_bytes(data)
        for decoder in ("libdav1d","libaom-av1"):
            got=subprocess.check_output(["ffmpeg","-v","error","-threads","1","-c:v",decoder,"-i",str(path),"-frames:v","2","-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=20)
            need(got==ref+y,"dual decode "+route+" "+decoder)
        row=dict(route=route,nonzero=len(moved),fractional=sum(any(z%8 for z in l["mv"]) for l in moved),inter_bits=len(second)*8,sse=l["sse"],recon_sha256=sha(ref+y),ivf_sha256=sha(data));rows.append(row);print("B02_LEGAL",json.dumps(row),flush=True)
    report=dict(input_sha256=sha(raw),original_reference_sha256=sha(raw[:f]),committed_reference_sha256=sha(ref),shortlist_sha256=sha(wire),scored=dict(counter),routes=rows)
    need(report["original_reference_sha256"]!=report["committed_reference_sha256"],"open/closed reference distinction")
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n");print("B02_LEGAL_PASS",json.dumps(report),flush=True)
if __name__=="__main__":main()

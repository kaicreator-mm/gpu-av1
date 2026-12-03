#!/usr/bin/env python3
"""Motion search feasibility only: no AV1 wire, no GPU launch, no codec changes."""
import argparse,ctypes as C,hashlib,json,pathlib,random,time,statistics,os
class Result(C.Structure):
    _fields_=[("dx",C.c_int),("dy",C.c_int),("sse",C.c_int64),("zero_sse",C.c_int64),("candidates",C.c_int64)]
def sha(x):return hashlib.sha256(x).hexdigest()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def planes(w,h):
    return [(0,w,h),(w*h,w//2,h//2),(w*h+w*h//4,w//2,h//2)]
def generated(w,h):
    rng=random.Random(2872026+w+h)
    data=bytearray()
    for p,(_,pw,ph) in enumerate(planes(w,h)):
        for y in range(ph):
            data.extend((32+(x//7*13+y//9*17+p*27)%169+rng.randrange(24)) for x in range(pw))
    return bytes(data)
def shift(ref,w,h,dx,dy,brightness=0):
    data=bytearray()
    for p,(off,pw,ph) in enumerate(planes(w,h)):
        s=2 if p else 1
        u,v=dx//s,dy//s
        for y in range(ph):
            yy=max(0,min(ph-1,y+v))
            row=ref[off+yy*pw:off+(yy+1)*pw]
            if u>=0: shifted=row[u:]+row[-1:]*u
            else: shifted=row[:1]*(-u)+row[:pw+u]
            data.extend(max(0,min(255,x+brightness)) for x in shifted)
    return bytes(data)
def brute(src,ref,w,h,bx,by,radius):
    x,y=bx*64,by*64;best=None;zero=None;count=0
    for dy in range(-radius,radius+1,2):
        for dx in range(-radius,radius+1,2):
            if not (0<=x+dx<=w-64 and 0<=y+dy<=h-64):continue
            err=0
            for p,(off,pw,ph) in enumerate(planes(w,h)):
                scale=2 if p else 1;n=64//scale
                for j in range(n):
                    a=off+(y//scale+j)*pw+x//scale
                    b=off+((y+dy)//scale+j)*pw+(x+dx)//scale
                    err+=sum((u-v)**2 for u,v in zip(src[a:a+n],ref[b:b+n]))
            key=(err,abs(dx)+abs(dy),dy,dx)
            if best is None or key<best:best=key
            if dx==dy==0:zero=err
            count+=1
    return best[3],best[2],best[0],zero,count
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--library",required=True,type=pathlib.Path)
    p.add_argument("--output",required=True,type=pathlib.Path)
    p.add_argument("--accepted-recon",type=pathlib.Path)
    a=p.parse_args();lib=C.CDLL(str(a.library.resolve()));fn=lib.motion_search
    fn.argtypes=[C.c_void_p,C.c_void_p,C.c_int,C.c_int,C.c_int,C.c_int,C.c_int,C.POINTER(Result)]
    fn.restype=C.c_int
    need(os.sched_getaffinity(0)=={0},"pin CPU0 for this research comparison")
    rows=[];oracle=0;rejects=0
    cases=[]
    if a.accepted_recon:
        b=a.accepted_recon.read_bytes()
        need(sha(b)=="c68af7fb6c854999891d9884be7acb37e8925127cb3fe863d29884d3389a0de1","accepted recon hash mismatch")
        # Prior reconstructed AC-I frame, actual next source from existing fixture.
        import sys
        sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]/"g06f"/"integration"))
        from smoke import rawframe
        cases.append(("accepted-motion3",192,256,b[:73728],rawframe(1),None))
    for w,h in ((192,256),(1280,768),(1920,1088)):
        ref=generated(w,h);truth=(6,-4)
        src=shift(ref,w,h,*truth,brightness=0 if w==192 else 3)
        cases.append((f"translated-{w}x{h}",w,h,ref,src,truth))
    for name,w,h,ref,src,truth in cases:
        need(len(ref)==len(src)==w*h*3//2,"frame shape")
        inp=C.create_string_buffer(src);pred=C.create_string_buffer(ref)
        def run(radius):
            out=[]
            for by in range(h//64):
                for bx in range(w//64):
                    r=Result();need(fn(inp,pred,w,h,bx,by,radius,C.byref(r))==0,"search rejected")
                    out.append((r.dx,r.dy,r.sse,r.zero_sse,r.candidates))
            return out
        for args in ((w,h,0,0,3),(w,h,-1,0,16),(w,h,0,h//64,16)):
            r=Result()
            need(fn(inp,pred,*args,C.byref(r))!=0,"invalid domain accepted")
            rejects+=1
        timings=[];result=None
        for repeat in range(3):
            t=time.perf_counter();got=run(16);elapsed=(time.perf_counter()-t)*1000
            if result is not None:need(got==result,"non-deterministic")
            result=got;timings.append(elapsed)
        zero=run(0)
        need(all(r[2]<=r[3]==z[2] and z[4]==1 for r,z in zip(result,zero)),"zero control")
        for bx,by in ((0,0),(w//128,h//128),(w//64-1,h//64-1)):
            need(result[by*(w//64)+bx]==brute(src,ref,w,h,bx,by,16),"python oracle")
            oracle+=1
        matched=eligible=0
        if truth is not None:
            dx,dy=truth
            for i,r in enumerate(result):
                x=i%(w//64)*64;y=i//(w//64)*64
                if 0<=x+dx<=w-64 and 0<=y+dy<=h-64:
                    eligible+=1;matched+=r[:2]==truth
            need(matched==eligible,"known translation failed")
        total=sum(r[2] for r in result);baseline=sum(r[3] for r in result)
        count=sum(r[4] for r in result)
        row=dict(case=name,width=w,height=h,blocks=len(result),radius=16,step=2,
            candidates=count,pixel_comparisons=count*6144,search_sse=total,zero_sse=baseline,
            eligible_truth_blocks=eligible,matched_truth_blocks=matched,wall_ms=timings,
            median_ms=statistics.median(timings),source_sha256=sha(src),reference_sha256=sha(ref),
            selected_sha256=sha(json.dumps(result,separators=(",",":")).encode()))
        rows.append(row);print(json.dumps(row),flush=True)
    report=dict(schema="gpu-av1-g06h-motion-feasibility-v1",rows=rows,oracle_blocks=oracle,
        invalid_controls=rejects,library_sha256=sha(a.library.read_bytes()),
        scope="even integer in-frame YUV420 fixed SB64 diagnostic; no MV rate, residual coding, normative MV predictor, bitstream, GPU or production throughput")
    a.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(a.output),sha256=sha(a.output.read_bytes()))))
if __name__=="__main__":main()

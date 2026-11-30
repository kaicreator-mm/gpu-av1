"""E01 bounded JSON CLI and exact SM70 result projection."""
import sys,json,struct,hashlib,contextlib,ctypes as C
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'g06b'))
from driver import Device,compile_kernel,U,F
sys.path.insert(0,str(ROOT/'g06a'))
from candidate import parse
from primitives import Invalid
MAX_RAW=16*1024*1024
IN,OUT=5123,9218
SIZES=(4,8,16,32,64)
def require(x):
    if not x:raise Invalid()
def validate(q):
    require(type(q) is dict and set(q)=={'blocks'} and type(q['blocks']) is list and 1<=len(q['blocks'])<=128)
    ids=set()
    for b in q['blocks']:
        require(type(b) is dict and set(b)=={'size','qindex','ordinal','coeff','prediction'})
        n,k,i=b['size'],b['qindex'],b['ordinal']
        require(type(n) is int and n in SIZES and type(k) is int and 1<=k<=255 and type(i) is int and 0<=i<2**31 and i not in ids)
        ids.add(i)
        for name,l,lo,hi in [('coeff',min(n,32)**2,-1023,1023),('prediction',n*n,0,255)]:
            v=b[name];require(type(v) is list and len(v)==l and all(type(z) is int and lo<=z<=hi for z in v))
    return q['blocks']
def packed(b):
    a=[]
    for x in b:
        a.extend([x['size'],x['qindex'],x['ordinal'],*x['coeff'],*([0]*(1024-len(x['coeff']))),*x['prediction'],*([0]*(4096-len(x['prediction'])))])
    return struct.pack('<'+'i'*len(a),*a)
def project(blocks,raw):
    a=struct.unpack('<'+'i'*(len(raw)//4),raw);assert len(a)==OUT*len(blocks)
    out=[]
    for i,b in enumerate(blocks):
        off=i*OUT;o,e=a[off:off+2];n=b['size'];k=min(n,32)**2
        if o!=b['ordinal'] or e<0:raise RuntimeError('device identity/error invalid')
        if e:
            axis,v=divmod(e-1,64*4096);vec,rem=divmod(v,4096);stage,op=divmod(rem-1,128);op,comp=divmod(op,2)
            if axis not in (0,1) or not 0<=vec<n or not 2<=stage<=31:raise RuntimeError('device invalid failure location')
            out.append(dict(ordinal=o,status='NONCONFORMING_ARITHMETIC',axis=('row','column')[axis],vector=vec,stage=stage,operation=op,component=comp))
        else:
            deq=a[off+2:off+2+k];res=a[off+1026:off+1026+n*n];recon=a[off+5122:off+5122+n*n]
            if not all(-32768<=x<=32767 for x in deq) or not all(-16384<=x<=16383 for x in res) or not all(0<=x<=255 for x in recon):raise RuntimeError('device range')
            out.append(dict(ordinal=o,status='OK',dequant=list(deq),residual=list(res),recon=list(recon)))
    return out
def run_device(d,blocks,repeats=0):
    raw=packed(blocks);out,diag=d.compute('inverse_blocks',[raw],len(blocks)*OUT*4,len(blocks),64,len(blocks),repeats=repeats)
    return project(blocks,out),diag
def main():
    try:blocks=validate(parse(sys.stdin.buffer.read(MAX_RAW+1),MAX_RAW,16))
    except (Invalid,ValueError,UnicodeError,RecursionError):
        print('{"admission":"INVALID_REQUEST"}');print('{"launches":0,"device_initialized":false}',file=sys.stderr);return 0
    d=None;failure=None;receipt=None;phase='compile'
    try:
        with contextlib.redirect_stdout(sys.stderr):binary=compile_kernel(Path(__file__).with_name('inverse.cu').read_bytes())
        phase='initialize';d=Device(binary);phase='execution';out,diag=run_device(d,blocks)
    except Exception as e:
        failure=e;receipt=getattr(e,'failure_receipt',dict(phase=phase,primary=str(e),primary_type=type(e).__name__,cleanup_errors=[]))
    cleanup=[]
    if d is not None:
        try:cleanup=d.close()
        except Exception as e:
            cleanup=[str(e)]
            if failure is None:failure=e;receipt=dict(phase='cleanup',primary=str(e),primary_type=type(e).__name__,cleanup_errors=cleanup[:])
    if failure is not None or cleanup:
        if receipt is None:receipt=dict(phase='cleanup',primary=cleanup[0],primary_type='CleanupError',cleanup_errors=cleanup[:])
        receipt['final_cleanup_errors']=cleanup;print(json.dumps(dict(process_failure=receipt['primary'],failure_receipt=receipt,quarantined=bool(receipt.get('quarantined',False) or (d is not None and not d.context_destroyed)))),file=sys.stderr);return 1
    print(json.dumps(dict(launches=d.launches,context_destroyed=d.context_destroyed,cleanup_errors=cleanup,explicit_peak=d.peak,scratch_peak_bound=d.scratch_peak_bound,pinned_bytes=0,stats=diag)),file=sys.stderr)
    print(json.dumps(dict(admission='ACCEPTED',blocks=out),separators=(',',':')));return 0
if __name__=='__main__':raise SystemExit(main())

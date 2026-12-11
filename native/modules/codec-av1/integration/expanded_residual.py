"""Isolated fixed-Q8 residual witness. No production dispatch or global patch."""
import ctypes as C
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from schedule_portfolio import need
from stream_output import digest_file

@contextmanager
def expanded_scope(native,encoder,spec,lib,prefix,cap,*,inter=False,anchor_lib=None,validate_lib=None):
    from extract_cdf_tables import SPEC_BLOBS,git_blob_sha1,parse_c_array,cdf
    from inverse_scalar import inverse
    from backend import I,L,P
    need(native.qindex==8 and (prefix,cap) in ((16,63),(32,63),(32,255),(64,255)),'expanded residual scope')
    need(type(inter) is bool and (not inter or (prefix,cap)==(32,255)),'expanded inter scope')
    ap=encoder.__globals__;ac=ap['ac'];raw=(spec/'10.additional.tables.md').read_bytes()
    need(git_blob_sha1(raw)==SPEC_BLOBS['10.additional.tables.md'],'expanded spec pin')
    tables=raw.decode();scans={}
    for n in (16,32,64):
        s=parse_c_array(tables,'Default_Scan_'+str(min(n,32))+'x'+str(min(n,32)))[:prefix]
        need(s[:16]==ac.scan_for(n) and len(set(s))==prefix,'expanded scan identity');scans[n]=tuple(s)
    extra=parse_c_array(tables,'Default_Eob_Extra_Cdf')[0]
    def rows(t,p):return {str(i):cdf(x) for i,x in enumerate(extra[t][p])}
    # Same normative tables; only add the extra EOB rows omitted by the old prefix.
    cdf_new={**ac.CDF,'eob_extra':{str(t):{str(p):rows(t,p) for p in (0,1)} for t in (3,4)}}
    part={**ap['T'],'uv16_extra':rows(2,1),'y16_extra':rows(2,0)}
    fn=getattr(C.CDLL(str(Path(lib).resolve(strict=True))),'d01_project_prefix64' if prefix==64 else 'd01_project_prefix')
    fn.argtypes=[I,C.c_void_p,C.c_void_p,P,C.POINTER(L),I,I,P];fn.restype=C.c_int
    data={}
    for n,s in scans.items():
        basis=[]
        for pos in s[1:]:
            v=[0]*min(n,32)**2;v[pos]=32
            r=inverse(dict(size=n,qindex=8,ordinal=0,coeff=v,prediction=[128]*(n*n)))
            need(r['status']=='OK','expanded basis inverse')
            b=[x-128 for x in r['recon']];need(any(b),'expanded basis zero');basis.append(b)
        data[n]=((I*((prefix-1)*n*n))(*(v for b in basis for v in b)),(L*(prefix-1))(*(sum(v*v for v in b) for b in basis)))
    stats=dict(prefix=prefix,ac_cap=cap,projections=0,saturation=0,key_anchors=0,inter_anchors=0,library_sha256=digest_file(lib))
    def validate(v,n=32):
        need(type(v) in (list,tuple) and len(v)==min(n,32)**2 and all(type(x) is int for x in v),'expanded coefficient domain')
        need(abs(v[0])<=1023 and all(abs(v[p])<=cap for p in scans[n][1:]) and v.count(0)+sum(v[p]!=0 for p in scans[n])==len(v),'expanded coefficient bound')
    if validate_lib is not None:
        import importlib.util
        path=Path(validate_lib).resolve(strict=True)
        need(inter and (prefix,cap)==(32,255),'native expanded validation scope')
        ms=importlib.util.spec_from_file_location('_d01_expanded_validate',path)
        mod=importlib.util.module_from_spec(ms);ms.loader.exec_module(mod)
        domains={n:mod.domain(n,tuple(scan),cap) for n,scan in scans.items()}
        stats['validator_sha256']=digest_file(path)
        def validate(v,n=32):
            need(n in domains,'expanded native validation size')
            mod.validate(v,domains[n])
    def project(n,src,rec,q):
        b,norm=data[n];out=(I*(prefix-1))()
        need(fn(n,bytes(src),bytes(rec),b,norm,prefix-1,cap,out)==0,'expanded projection')
        v=[0]*min(n,32)**2;v[0]=q
        for p,z in zip(scans[n][1:],out):v[p]=z
        validate(v,n);stats['projections']+=1;stats['saturation']+=sum(abs(z)==cap for z in out)
        return v
    fused=None
    if anchor_lib is not None:
        from expanded_anchor import Anchor32
        need(inter and (prefix,cap)==(32,255),'fused anchor research scope')
        fused=Anchor32(native,scans,data,validate,anchor_lib)
    def descriptor(b):
        n=b['size'];o=b['ordinal']
        need(set(b)=={'size','qindex','ordinal','coeff','prediction'} and n in scans and b['qindex']==8 and type(o) is int and 0<=o<native.max_frames*native.blocks_per_frame,'expanded descriptor identity')
        validate(b['coeff'],n);need(type(b['prediction']) is list and len(b['prediction'])==n*n and all(type(x) is int and 0<=x<=255 for x in b['prediction']),'expanded prediction domain')
    def anchor(n,src,pred,pairs,ordinal):
        if fused is not None:return fused(n,src,pred,pairs,ordinal)
        if pairs is None:
            need(type(pred) is int,'expanded key anchor');q=native.select_dc(n,src,pred);prediction=[pred]*(n*n)
            stats['key_anchors']+=1
        else:
            need(inter and type(pred) is list and len(pred)==n*n,'expanded inter anchor')
            _,_,q,_=native.inter_score(n,src,pred,pairs);prediction=pred
            stats['inter_anchors']+=1
        b=dict(size=n,qindex=8,ordinal=ordinal,coeff=[q]+[0]*(min(n,32)**2-1),prediction=prediction)
        r=native.candidates([b])[0];need(r['status']=='OK','expanded DC inverse')
        return native.sse(n,src,r['recon']),q,r['recon'],project(n,src,r['recon'],q)
    # Load the existing entropy syntax writer into a private namespace and
    # change only its explicit EOB guard; no native 16-slot cost ABI reuse.
    import inspect
    source=inspect.getsource(ac.encode_txb)
    old='need(1 <= eob <= 16, "EOB outside bounded prefix")'
    need(source.count(old)==1,'expanded writer exact guard')
    ns=dict(ac.__dict__,CDF=cdf_new,scan_for=lambda n:scans[n],validate_coeff=validate)
    exec(compile(source.replace(old,'need(1 <= eob <= '+str(prefix)+', "EOB outside bounded prefix")'),'<expanded-coeff-writer>','exec'),ns)
    with patch.object(ac,'scan_for',lambda n:scans[n]),patch.object(ac,'validate_coeff',validate),patch.object(ac,'CDF',cdf_new),patch.object(ac,'encode_txb',ns['encode_txb']),patch.dict(ap,{'C':cdf_new,'T':part}),patch.object(native,'_descriptor',descriptor),patch.object(native,'adaptive_anchor',anchor):
        yield stats
        if fused is not None:
            z=fused.finish();stats.update(projections=z['calls'],key_anchors=z['key_anchors'],inter_anchors=z['inter_anchors'],saturation=z['saturation'],fused_anchor=z)

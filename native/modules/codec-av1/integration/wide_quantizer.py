"""D01 explicit fixed-Q codec adapter; legacy modules remain unchanged.
For added Q values, use private module instances (never patch sys.modules
or the imported legacy CDFs). Only non-frontier, non-graph, unfiltered
closed GOPs are admitted. No expansion of rate or level bounds.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

LEGACY=tuple(range(128,241,16))
GRID=(8,32,56,80,104,128,152,176,192,208,232,252)
SUPPORTED=frozenset(LEGACY+GRID)
ASSET_SHA='239ba7a70cc72fc629b135d50fa1f856a46c7f35c6f3df0cc79094d402bc7cf9'

def need(ok,why):
    if not ok:raise ValueError(why)

def supported(q):return type(q) is int and q in SUPPORTED

def context(q):
    need(supported(q),'wide qindex scope')
    return 0 if q<=20 else 1 if q<=60 else 2 if q<=120 else 3

def check_scope(q,*,frontier=False,graph_pins=None,filter_pin=None,gpu_filters=False):
    need(supported(q),'wide qindex scope')
    need(q in LEGACY or not (frontier or graph_pins is not None or filter_pin is not None or gpu_filters),'extended Q requires plain rolling strategy')

def assets():
    raw=Path(__file__).with_name('qcontexts.json').read_bytes()
    need(hashlib.sha256(raw).hexdigest()==ASSET_SHA,'Q CDF asset drift')
    d=json.loads(raw)
    need(d['schema']=='gpu-av1.d01.coeff-context-assets.v1' and d['qctx3_exact'] is True and set(d['contexts'])=={'0','1','2','3'},'Q CDF asset schema')
    return d

def private_module(original,name):
    # Same pinned legacy source and relative file assets; separate module globals.
    spec=importlib.util.spec_from_file_location(name,original.__file__)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m

def frame_headers(prior,selected,q):
    def rewrite(fn,*args):
        _,fields=fn(*args);b=prior.Bits()
        need(sum(r['name']=='base_q_idx' for r in fields)==1,'header Q field')
        for r in fields:
            b.put(r['name'],r['width'],q if r['name']=='base_q_idx' else r['value'])
        return prior.obu(3,b.finish(160)),b.ledger
    def key(qindex,*args):
        need(qindex==q,'key Q mismatch')
        return rewrite(prior.header,128,*args)
    def inter(plan,qindex,*args):
        need(qindex==q,'inter Q mismatch')
        return rewrite(selected,plan,128,*args)
    return SimpleNamespace(seq=prior.seq,obu=prior.obu,header=key),inter

def adapter(q,base,prior,selected,encoder):
    need(supported(q),'wide qindex scope')
    if q in LEGACY:return base,prior,selected,encoder
    import ac_wire as legacy_ac
    from inverse_scalar import AC
    data=assets()['contexts'][str(context(q))]
    ac=private_module(legacy_ac,'d01_quant_ac')
    ap=private_module(SimpleNamespace(__file__=encoder.__code__.co_filename),'d01_quant_partition')
    ac.CDF={**ac.CDF,**data['ac']}
    ap.ac=ac;ap.C=ac.CDF;ap.T={**ap.T,**data['partition']}
    class NativeQ(base):
        def set_quantizer(self,qindex):
            need(qindex==q,'native Q identity')
            self.qindex=q;self.small_tables=None
            self.rd_lambda=legacy_ac.RD_LAMBDA*(AC[q]/AC[128])**2
            levels,self.levels,self.basis=self._quant_tables(q)
            self.inter_levels={}
            for n,rows in levels.items():
                best={}
                for k,r in rows:
                    if r not in best or (abs(k),k)<(abs(best[r]),best[r]):best[r]=k
                self.inter_levels[n]=sorted(best.items())
    p,i=frame_headers(prior,selected,q)
    return NativeQ,p,i,ap.encode_frame

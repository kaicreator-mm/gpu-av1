"""Explicit pinned C++ candidate syntax experiment; original CDFs and row contract."""
import importlib.util
from pathlib import Path
from contextlib import contextmanager
from unittest.mock import patch
from hashlib import sha256
import adaptive_partition as ap
import ac_wire as ac

FIELDS=("all_zero","inter_tx_type","eob","eob_extra","eob_extra_bit","coeff_base_eob","coeff_base","coeff_br","dc_sign","sign_bit","golomb_length_bit","golomb_data_bit")
OFFSET=[[0,1,6,6,21],[1,6,6,21,21],[6,6,21,21,21],[6,21,21,21,21],[21,21,21,21,21]]
def load(path,digest):
    path=Path(path).resolve()
    ac.need(sha256(path.read_bytes()).hexdigest()==digest,"coefficient plan binary pin")
    c=ac.CDF["dct_dct_context"]
    ac.need(c["sig_ref_diff_offset_2d"]==[[0,1],[1,0],[1,1],[0,2],[2,0]] and c["mag_ref_offset_2d"]==[[0,1],[1,0],[1,1]] and c["coeff_base_ctx_offset_tx32"]==c["coeff_base_ctx_offset_tx64"]==ap.T["offset16"]==OFFSET and ac.SCAN==[0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5],"coefficient context pins")
    spec=importlib.util.spec_from_file_location("_coeff_plan",path);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod
def rows(mod,v,p,x,y,index,prof):
    ac.need(prof is not None and prof.get("offset",OFFSET)==OFFSET,"native coefficient profile")
    n=prof["size"];raw,cul,dc=mod.plan(v,n,prof["skip_ctx"],prof["sign_ctx"],int("tx_type_cdf" in prof))
    out=[];ptype=str(int(p!=0))
    for f,s,c,i,pos,level in raw:
        name=FIELDS[f]
        if f==0:cdf=prof["skip_cdf"]
        elif f==1:cdf=prof["tx_type_cdf"]
        elif f==2:cdf=prof["eob"];name="eob_pt_256" if n==16 else "eob_pt_1024"
        elif f in (3,5,6,7):cdf=prof[{3:"extra",5:"base_eob",6:"base",7:"br"}[f]][str(c)]
        elif f==8:cdf=ac.CDF["dc_sign"][ptype][str(c)]
        else:cdf=ac.UNIFORM
        ac.append_symbol(out,name,s,cdf,index,x,y,p,c,i,pos,level)
    return out,(cul,dc)
@contextmanager
def coefficient_plan(path=None,digest=None):
    if path is None:
        ac.need(digest is None,"coefficient plan pin without library");yield None;return
    mod=load(path,digest);stats=dict(calls=0,symbols=0)
    def execute(*args):
        r=rows(mod,*args);stats["calls"]+=1;stats["symbols"]+=len(r[0]);return r
    with patch.object(ap,"tx_rows",execute):yield stats

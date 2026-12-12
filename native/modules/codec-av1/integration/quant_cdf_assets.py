"""Generate coefficient context assets from exact inherited AV1 spec blobs.
No codec dispatch or modification of legacy CDF state. Context 3 must match
both previously accepted assets exactly (as parsed JSON).
"""
import argparse
import hashlib
import json
from pathlib import Path

def need(ok,why):
    if not ok: raise ValueError(why)

def generate(spec, legacy, parser):
    from importlib.util import spec_from_file_location, module_from_spec
    m=spec_from_file_location('pinned_cdf_parser',parser);x=module_from_spec(m);m.loader.exec_module(x)
    spec=Path(spec);legacy=Path(legacy)
    texts={}
    for name,expected in x.SPEC_BLOBS.items():
        raw=(spec/name).read_bytes()
        need(x.git_blob_sha1(raw)==expected,'spec blob drift '+name)
        texts[name]=raw.decode()
    old={}
    for name,expected in [('cdf_tables.json','306955897927e5e74da97be6d3da5126cda2e73ff96bea542e1aaad4fe6f0b70'),('partition_cdf.json','6849b4581b5e8c2f5d54617f444bcfbb581b3cd21c8354108b5df04e0faef0ef')]:
        raw=(legacy/name).read_bytes();need(hashlib.sha256(raw).hexdigest()==expected,'legacy CDF pin');old[name]=json.loads(raw)
    tables={k:x.parse_c_array(texts['10.additional.tables.md'],v) for k,v in dict(skip='Default_Txb_Skip_Cdf',eob='Default_Eob_Pt_1024_Cdf',eob16='Default_Eob_Pt_256_Cdf',extra='Default_Eob_Extra_Cdf',sign='Default_Dc_Sign_Cdf',base_eob='Default_Coeff_Base_Eob_Cdf',base='Default_Coeff_Base_Cdf',br='Default_Coeff_Br_Cdf').items()}
    need(all(len(t)==4 for t in tables.values()),'four coefficient contexts')
    def row(r):
        v=x.cdf(r);need(all(type(i) is int and 0<i<=32768 for i in v) and all(a<b for a,b in zip(v,v[1:])),'invalid CDF row')
        return v
    def rows(a):return {str(i):row(r) for i,r in enumerate(a)}
    def subset(a,ids):return {str(i):row(a[i]) for i in ids}
    result={}
    for q in range(4):
        skip,eob,eob16,extra,sign,base_eob,base,br=(tables[k][q] for k in ('skip','eob','eob16','extra','sign','base_eob','base','br'))
        a=dict(txb_skip=dict(y_ctx0=row(skip[4][0]),**{'uv_ctx'+str(i):row(skip[3][i]) for i in (7,8,9)}),
               eob_pt_1024=rows(eob),dc_sign={str(p):rows(sign[p]) for p in range(2)},
               eob_extra={str(t):{str(p):subset(extra[t][p],range(3)) for p in range(2)} for t in (3,4)},
               coeff_base_eob={str(t):{str(p):rows(base_eob[t][p]) for p in range(2)} for t in (3,4)},
               coeff_base={str(t):{str(p):rows(base[t][p]) for p in range(2)} for t in (3,4)},
               coeff_br={str(p):rows(br[3][p]) for p in range(2)})
        b=dict(y32_sub_skip=subset(skip[3],range(1,7)),y16_sub_skip=subset(skip[2],range(1,7)),y32_skip=row(skip[3][0]),uv16_skip=subset(skip[2],(7,8,9)))
        for p,prefix in ((0,'y16'),(1,'uv16')):
            b.update({prefix+'_eob':row(eob16[p][0]),prefix+'_extra':subset(extra[2][p],range(3)),prefix+'_base_eob':rows(base_eob[2][p]),prefix+'_base':rows(base[2][p]),prefix+'_br':rows(br[2][p])})
        result[str(q)]=dict(ac=a,partition=b)
    for n,k in [('cdf_tables.json','ac'),('partition_cdf.json','partition')]:
        need(all(old[n][key]==value for key,value in result['3'][k].items()),'qctx3 regression '+n)
    return dict(schema='gpu-av1.d01.coeff-context-assets.v1',spec_commit=x.SPEC_COMMIT,spec_blob_sha1=x.SPEC_BLOBS,contexts=result,qctx3_exact=True,formal_authority=False)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--spec',required=True);p.add_argument('--legacy',required=True);p.add_argument('--parser',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    v=generate(a.spec,a.legacy,a.parser)
    with a.output.open('x') as f:json.dump(v,f,sort_keys=True,separators=(',',':'));f.write('\n')

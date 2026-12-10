"""Read-only B00 curve-domain audit. No anchor selection or candidate timing gate."""
import math
import itertools
import re

ARMS=('aom-good8','aom-rt8','svt-p10','svt-p12')
CRFS=(28,36,44,52)


def need(ok, why):
    if not ok: raise ValueError(why)


def effective_preset(arm, log):
    need(arm in ARMS, 'unknown arm')
    if not arm.startswith('svt'): return None
    matches=re.findall(r'preset / tune / pred struct\s*:\s*(\d+)\s*/',log)
    need(len(matches)==1, 'effective preset witness')
    p=int(matches[0])
    need((arm,p) in (('svt-p10',10),('svt-p12',11),('svt-p12',12)), 'unexpected preset')
    if arm=='svt-p12' and p==11:
        need('Preset M12 is mapped to M11.' in log,'missing preset remapping witness')
    return p


def audit(summary):
    need(summary['status']=='DIAGNOSTIC_AGGREGATION_ONLY' and summary['anchor_selected'] is False and summary['product_qualified'] is False,'summary authority')
    rows=summary['points'];families=sorted({r['family'] for r in rows})
    need(len(families)==summary['independent_families']==3 and len(rows)==48,'matrix shape')
    keys=[(r['family'],r['arm'],r['crf']) for r in rows]
    need(len(set(keys))==48 and set(keys)==set(itertools.product(families,ARMS,CRFS)),'matrix coverage')
    curves=[];comparisons=[]
    for f in families:
        by={}
        for arm in ARMS:
            points=sorted((r for r in rows if r['family']==f and r['arm']==arm),key=lambda r:r['crf'])
            values=[]
            for p in points:
                need(p['replicates']==3,'replicate count')
                m=p['metrics'];v={}
                for k in ('psnr_db','payload_bps','fps','ssim'):
                    a,b,c=(m[k][z] for z in ('minimum','median','maximum'))
                    need(all(type(x) in (int,float) and math.isfinite(x) for x in (a,b,c)) and a<=b<=c,'metric domain')
                    need(a>0 if k in ('fps','payload_bps') else a>=0 and (k!='ssim' or c<=1),'metric range')
                    v[k]=b
                values.append(dict(crf=p['crf'],**v))
            strict=all(a['psnr_db']>b['psnr_db'] and a['payload_bps']>b['payload_bps'] for a,b in zip(values,values[1:]))
            by[arm]=dict(family=f,arm=arm,points=values,strict_monotonic=strict,quality_interval=[values[-1]['psnr_db'],values[0]['psnr_db']])
            curves.append(by[arm])
        for a,b in itertools.combinations(ARMS,2):
            x,y=by[a],by[b];lo=max(x['quality_interval'][0],y['quality_interval'][0]);hi=min(x['quality_interval'][1],y['quality_interval'][1])
            ok=x['strict_monotonic'] and y['strict_monotonic'] and lo<hi
            counts=[sum(lo<=p['psnr_db']<=hi for p in z['points']) if ok else 0 for z in (x,y)]
            comparisons.append(dict(family=f,arms=[a,b],common_interval=[lo,hi] if ok else None,positive_overlap=ok,measured_points_inside=counts,all_four_inside=ok and counts==[4,4]))
    return dict(status='CURVE_DOMAIN_AUDIT_ONLY',curves=curves,comparisons=comparisons,anchor_selected=False,product_qualified=False,formal_authority=False)

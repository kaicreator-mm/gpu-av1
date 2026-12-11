"""Prospective B00/D01 quality-domain contract. Never dispatches or grants authority."""
import hashlib, json, math, re, statistics
from pathlib import Path
from benchmark_core import need, sha256
from comparator_matrix import digest
from curve_scope import audit, effective_preset
from bd_rate import bd_rate
from source_admission import pin_tools

SUMMARY='f0d09e5c863855f1ad728de89f09923cd4a910a56b86b911c78cdc9b54e38761'
PROTOCOL='a53273c5b090057da6745ef73e11045738c1fa02e0efecf4c1e7b417c9e03857'
MATRIX='9eedaba908c5c3afc13dcc0b5fc1f8304fae045286e9416e6106ce216e4f7e03'
TUNING='970f342bb7160da6d1223029f7b0491d2aea18cfb09bb174ab8d790a8b402115'
Q_GRID=(8,32,56,80,104,128,152,176,192,208,232,252)
CRFS=(28,36,44,52)
PROFILE=dict(width=1920,height=1080,frames=360,fps=30,gop=120,threads=16,pixel_format='yuv420p')

def seal(root, protocol, tuning):
    root=Path(root); sf=root/'matrix-summary.json'
    need(sha256(sf)==SUMMARY,'summary drift')
    need(digest(protocol)==PROTOCOL and digest(tuning)==TUNING,'frozen protocol/tuning drift')
    s=json.loads(sf.read_text()); audit(s)
    families={x['family']:x['normalized_sha256'] for x in tuning['families']}
    need(len(families)==3 and len(set(families.values()))==3,'tuning family identity')
    tools=pin_tools('/usr/bin/ffmpeg','/usr/bin/ffprobe')
    legacy_tool_hash=hashlib.sha256(json.dumps(tools,indent=2).encode()).hexdigest()
    need(legacy_tool_hash==tuning['tool_pins_sha256'],'toolchain drift')
    groups={}
    for path in sorted(root.glob('*/receipt.json')):
        r=json.loads(path.read_text())
        if r['arm']!='svt-p10': continue
        env=json.loads((path.parent/'envelope.json').read_text())
        need(env['receipt_sha256']==sha256(path) and env['matrix_sha256']==MATRIX,'receipt seal')
        log=(path.parent/'encode.log').read_text()
        need(effective_preset(r['arm'],log)==10 and 'Encoder Lib v2.3.0' in log and re.search(r'10\s*/\s*PSNR\s*/\s*random access',log),'effective encoder config')
        need(all(r[k]==PROFILE[k] for k in ('width','height','frames','fps','gop','threads')),'profile drift')
        need(r['dual_decoder_exact'] is True and r['fixed_gop_verified'] is True,'correctness evidence')
        need(r['ffmpeg_sha256']==tools['/usr/bin/ffmpeg']['sha256'] and r['ffprobe_sha256']==tools['/usr/bin/ffprobe']['sha256'],'binary drift')
        names=[f for f,h in families.items() if h==r['source_sha256']]
        need(len(names)==1 and r['crf'] in CRFS,'anchor receipt identity')
        groups.setdefault((names[0],r['crf']),[]).append((r,sha256(path),sha256(path.parent/'encode.log')))
    need(len(groups)==12 and all(len(v)==3 for v in groups.values()),'anchor coverage')
    targets=[]
    for f,h in sorted(families.items()):
        points=[]
        for q in CRFS:
            rows=groups[f,q]
            m=next(p['metrics'] for p in s['points'] if p['family']==f and p['arm']=='svt-p10' and p['crf']==q)
            for r,_,_ in rows:
                need(r['psnr_db']==m['psnr_db']['median'] and r['bitrate_bps']==m['payload_bps']['median'],'summary disagreement')
            points.append(dict(crf=q,psnr_db=m['psnr_db']['median'],payload_bps=m['payload_bps']['median'],
                               receipt_sha256=[v[1] for v in rows],log_sha256=[v[2] for v in rows]))
        targets.append(dict(family=f,normalized_sha256=h,points=points,required_psnr_db=[points[-1]['psnr_db'],points[0]['psnr_db']],timing_target_db=points[1]['psnr_db']))
    return dict(schema='gpu-av1.r5.formal-anchor.v1',status='PROSPECTIVE_REVIEW_REQUIRED',formal_authority=False,
                original_protocol_sha256=PROTOCOL,matrix_sha256=MATRIX,summary_sha256=SUMMARY,tuning_sha256=TUNING,
                anchor=dict(arm='svt-p10',requested_preset=10,effective_preset=10,svt_version='2.3.0',tune='PSNR',prediction='random access',tool_pins_sha256=legacy_tool_hash,canonical_tool_pins_sha256=digest(tools),profile=PROFILE,crfs=list(CRFS)),
                reason='Reproducible effective preset without fallback; retain the P10 sustained witness configuration, not selected on speed or ease of beating.',
                targets=targets,candidate_qindices=list(Q_GRID),candidate_grid_policy='all 12 unique fixed Q points per family; failed or missing point is HOLD; no favorable dropping or retries',max_candidate_quality_encodes=36,max_fresh_paired_encodes=18,additional_baseline_curve_encodes=0,
                pairing=dict(anchor_crf=36,replicates=3,orders=['anchor,candidate','candidate,anchor','anchor,candidate'],quality_delta_db=[0,0.1],scope='normalized raw source through complete IVF publication; verification separately; same machine/resource cap; no concurrent benchmark workload'),
                gates=dict(bd_rate_pct_max=5,overlap_points_min=4,median_speedup_min=1.10,every_speedup_strictly_gt=1.0,extrapolation=False),
                resource_ref='#99/7597576566',custody_ref='#99/7581733290',holdout_locked=True,
                prerequisites=['independent focused admission and B00 integration','exact candidate source/build/config seal','actual configurable Q and GOP120 support; no short-GOP or fixed-Q proxy','owner bounded budget disposition','same resource and measurement scope; leases and idle gate'])

def qualify_curve(target, measurements):
    """All measured rows retained; no fitting fake points or favorable dropping."""
    need(len(measurements)==len(Q_GRID),'complete fixed candidate measurement grid')
    qs=[p['qindex'] for p in measurements]
    need(set(qs)==set(Q_GRID) and all(type(q) is int for q in qs),'candidate Q scope')
    a=[(p['psnr_db'],p['payload_bps']) for p in target['points']]
    b=[(p['psnr_db'],p['payload_bps']) for p in measurements]
    result=bd_rate(a,b)
    need(result['common_psnr_db']==target['required_psnr_db'],'anchor full-domain coverage')
    need(result['bd_rate_pct']<=5,'BD-rate gate')
    eligible=[p for p in measurements if 0<=p['psnr_db']-target['timing_target_db']<=0.1]
    need(eligible,'no conservative same-quality timing workpoint')
    best=min(eligible,key=lambda p:(p['psnr_db']-target['timing_target_db'],p['qindex']))
    return dict(curve=result,timing_qindex=best['qindex'],formal_authority=False)

def paired_speedup(target, pairs):
    need(len(pairs)==3,'exact paired replicate count')
    ratios=[]
    for i,p in enumerate(pairs):
        need(p['order']==('anchor,candidate' if i!=1 else 'candidate,anchor'),'paired order')
        need(all(type(p[k]) in (int,float) and math.isfinite(p[k]) and p[k]>0 for k in ('anchor_ns','candidate_ns')),'time')
        need(abs(p['anchor_psnr_db']-target['timing_target_db'])<=1e-6,'anchor quality drift')
        need(0<=p['candidate_psnr_db']-p['anchor_psnr_db']<=0.1,'paired quality mismatch')
        ratios.append(p['anchor_ns']/p['candidate_ns'])
    med=statistics.median(ratios)
    return dict(ratios=ratios,minimum=min(ratios),median=med,maximum=max(ratios),pass_numeric=min(ratios)>1 and med>=1.10,formal_authority=False)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--protocol',required=True);p.add_argument('--tuning',required=True);p.add_argument('--output',required=True)
    a=p.parse_args()
    plan=seal(a.root,json.loads(Path(a.protocol).read_text()),json.loads(Path(a.tuning).read_text()))
    with Path(a.output).open('x') as f: json.dump(plan,f,sort_keys=True,indent=2);f.write('\n')

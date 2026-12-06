"""I01 offline evidence index; no CUDA, no runtime policy or default promotion.

Consume exact archived receipts, retain per-workload/per-configuration costs.
Stage intervals overlap and are not additive. A single ABBA is exploratory.
"""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / 'results'
CAP = 128 * 1024 * 1024
SLICES = (16, 17, 18, 20, 21, 22, 23, 27, 28)
EXPECTED = {
    16: {'s09-root:abba', 's09-child:abba', 's09-resident:abba', 's09-resource:abba', 's09-operations:abba', 's09-serial:abba', 's09-resident:stages'},
    17: {'s09-child:stages', 's09-operations:stages', 's09-resource:stages', 's09-root:stages'},
    18: {'a02-small:abba', 'a02-small:stages'},
    20: {'fixed16-warp:abba', 'fixed32-warp:abba', 'batch32-warp:abba'},
    21: {'batch32-pred:abba'},
    22: {'a04-wiener:abba', 'a04-wiener:stages', 'a04-sgr:abba', 'a04-sgr:stages'},
    23: {'a05-wiener-chain:abba', 'a05-wiener-chain:stages', 'a05-sgr-chain:abba', 'a05-sgr-chain:stages', 'a05-combined:abba', 'a05-combined:stages'},
    27: {'a01-projection:abba', 'a01-projection:stages', 'i01-plain-child:abba', 'i01-plain-child:stages', 'i01-plain-serial:abba'},
    28: {'i01-wiener-combined:abba','i01-wiener-combined:stages','i01-sgr-chain:abba','i01-sgr-chain:stages'},
}

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def hash_value(s):
    return isinstance(s, str) and len(s) == 64 and all(c in '0123456789abcdef' for c in s)

def positive(v):
    return type(v) in (float, int) and math.isfinite(v) and v > 0

def nonnegative(v):
    return type(v) is int and v >= 0

def source_pin(parent):
    return parent.get('codec_source') or parent.get('source') or dict(head=parent['source_head'], tree=parent['source_tree'])

def verify_profile(p):
    need(p.get('physical') is True and p.get('source') == 'driver_attributes' and p.get('compute_capability') == [7, 0] and 'sm70' in p['capabilities'], 'physical SM70 profile')

def counters(m, motion):
    d=m['device']; total=d['device_plus_scratch']; allocated=d['device_bytes']; scratch=d['scratch_bytes']
    need(d['context_destroyed'] is True and d['cleanup_errors']==[], 'context retirement')
    need(all(nonnegative(v) for v in (total,allocated,scratch,d['launches'])) and 0 < total <= CAP and total==allocated+scratch, 'aggregate device bound')
    row=dict(wall_ms=m['wall_ms'], launches=d['launches'], device_bytes=allocated, scratch_bound_bytes=scratch, device_plus_scratch=total)
    need(positive(row['wall_ms']), 'wall timing')
    if motion:
        for k in ('score_ms','reduce_ms'):
            vals=[b[k] for b in d['batches']]; need(vals and all(positive(v) for v in vals), 'motion event timing');row[k]=sum(vals)
    else:
        verify_profile(d['hardware_profile'])
        for k in ('upload_bytes','download_bytes'):
            need(nonnegative(d[k]), 'transfer count');row[k]=d[k]
        if d['loop_filters'] is not None:
            f=d['loop_filters'];need(not f['chain_active'] and not f['publication_pending'], 'filter retirement')
            row['filter']={k:f[k] for k in ('launches','upload_bytes','download_bytes','stage_waits','scratch','saved_upload_bytes')}
    return row

def comparison(r, parent, path, artifact_sha):
    need(r.get('physical_cuda') is True and r.get('dual_decoder_exact') is True and r.get('promotion') is False, 'physical exact receipt only')
    pin = parent['source_by_case'][r['plan']['case']] if 'source_by_case' in parent else source_pin(parent)
    need(r['source']==pin and r['cubin_sha256']==parent['cubin_sha256'], 'source/cubin binding')
    need(hash_value(r['cubin_sha256']), 'cubin digest')
    need(r['scope']['memory_max']==2**31 and r['scope']['memory_swap_max']==0 and r['before']['name']=='Tesla V100-SXM2-16GB', 'physical resource scope')
    motion=r['schema']=='hw-r2.a03.v1'
    if motion:
        need(len(r['comparisons'])==1, 'isolated motion comparison');c=r['comparisons'][0];p=c['plan'];rows=c['runs'];summary=c['summary'];verify_profile(c['resources']['profile']);need(c['resources']['context_destroyed'], 'attribute context retired')
        workload=dict(geometry=r['geometry'],frames=r['frames'],keys=r['keys'],qindex=r['qindex'],radius=p['radius'],half=p['half'],kind='motion')
        output={k:rows[0][k] for k in ('input_sha256','ivf_sha256','ledger_sha256','recon_sha256')}
        need(all(all(x[k]==v for k,v in output.items()) for x in rows),'motion exact outputs')
        phase='abba';protocol='ABBA_existing_events'
    else:
        need(r['schema']=='hw-r2.physical-comparison.v1','comparison schema');p=r['plan'];rows=r['runs'];summary=r['summary'];phase=p['phase'];protocol='uninstrumented_ABBA' if phase=='abba' else 'instrumented_only'
        workload={k:p[k] for k in ('geometry','frames','keys','qindex','workload')};workload['kind']='adaptive'
        output={k:r[k] for k in ('input_sha256','ivf_sha256','ledger_sha256','recon_sha256')}
    need(all(hash_value(v) for v in output.values()), 'output digests')
    need(phase in ('abba','stages') and summary['kind']==protocol and summary['promotion'] is False,'timing protocol')
    order=['reference','candidate','candidate','reference'] if phase=='abba' else ['reference','candidate']
    need([x['arm'] for x in rows]==order and [x['arm'] for x in p['runs']]==order,'arm order')
    flags={}
    values={'reference':[],'candidate':[]}
    for x,planned in zip(rows,p['runs']):
        arm=x['arm'];need(x['flags']==planned['flags'] and (arm not in flags or flags[arm]==x['flags']),'arm configuration');flags[arm]=x['flags'];m=x['metrics'];v=counters(m,motion)
        if not motion:
            t=m['device'].get('stage_timing');need((t is not None)==(phase=='stages'),'instrumentation separation')
            if t is not None:
                need(t['device_interval_is_overlapping'] is True and all(nonnegative(y) for y in t['ns'].values()),'overlap-aware stage metrics');v['overlapping_stage_ns']=t['ns']
        values[arm].append(v)
    need(flags['reference']!=flags['candidate'],'identical configurations')
    a,b=([v['wall_ms'] for v in values[arm]] for arm in ('reference','candidate'))
    ma,mb=statistics.median(a),statistics.median(b)
    if phase=='abba':
        if motion:
            need(math.isclose(summary['medians']['reference']['wall_ms'],ma) and math.isclose(summary['medians']['candidate']['wall_ms'],mb),'motion summary')
        else:
            need(summary['wall_ms']=={'reference':a,'candidate':b} and math.isclose(summary['median_ratio'],ma/mb),'ABBA summary')
        faster=max(b)<min(a);need(summary['both_candidate_runs_faster']==faster,'summary ordering')
        observation='candidate_samples_faster' if faster else 'reference_samples_faster' if max(a)<min(b) else 'overlap_or_tie'
    else:observation='diagnostic_only'
    return dict(case=p['case'],phase=phase,protocol=protocol,source=r['source'],cubin_sha256=r['cubin_sha256'],artifact=path,artifact_sha256=artifact_sha,workload=workload,output=output,flags=flags,samples=values,median_wall_ms={'reference':ma,'candidate':mb},wall_reduction_pct=100*(1-mb/ma) if phase=='abba' else None,observation=observation,eligible_for_default=False)

def load(root=RESULTS):
    out=[];pins={}
    for n in SLICES:
        p=root/f'hw-r2-slice{n}.json';raw=p.read_bytes();parent=json.loads(raw);pins[p.name]=digest(raw);need(parent['physical_cuda'] is True and str(parent['slice'])==str(n),'parent receipt')
        seen=set()
        for key,h in parent['artifacts'].items():
            rel=key if key.startswith('hw-r2-') else f'hw-r2-slice{n}-physical/{key}'
            path=root/rel;blob=path.read_bytes();need(digest(blob)==h,'artifact SHA256: '+rel)
            if path.suffix!='.json':continue
            r=json.loads(blob)
            if r.get('schema') not in ('hw-r2.physical-comparison.v1','hw-r2.a03.v1') or r.get('physical_cuda') is not True:continue
            row=comparison(r,parent,rel,h);ident=row['case']+':'+row['phase'];need(ident not in seen,'duplicate comparison');seen.add(ident);out.append(row)
        need(seen==EXPECTED[n],f'slice {n} completeness: {seen}')
    need(len({(x['case'],x['phase']) for x in out})==len(out),'duplicate cross-slice case')
    return dict(schema='hw-r2.i01.offline-evidence.v1',parent_sha256=pins,observations=sorted(out,key=lambda x:(x['case'],x['phase'])),missing=['I02 real video/native1080p'],policy='reference defaults unchanged; no cross-group speed aggregation; stage intervals overlap; single ABBA exploratory',new_physical_runs=0,physical_acceptance=False,promotion=False)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args();r=load();a.output.write_text(json.dumps(r,sort_keys=True,indent=2)+'\n');print('observations',len(r['observations']));
    for x in r['observations']:
        if x['phase']=='abba':print(x['case'],round(x['wall_reduction_pct'],3),x['observation'])

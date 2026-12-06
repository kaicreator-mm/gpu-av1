"""I01 measured configuration selection for explicitly scoped experiments.

This consumes verified physical evidence, not a general runtime cost model.
Rank each complete candidate by conservative savings within its own ABBA;
never multiply isolated speedups or claim an inter-candidate direct race.
"""
import argparse,json,math,statistics
from pathlib import Path
from integration_cost_evidence import load,need,CAP
from integration_hw_r2 import CANDIDATES
from physical_hw_r2 import FLAGS

SOURCE={'head':'eb1ab1dc8f5105c547501626ad06ec196fa7c721','tree':'008de9374d6162f57e64e9852ce64f0bd0bf062f'}
CUBIN='8c97c4b46f00a2ad16509f013891466133be6b0fbdf1541521f2a72a9b0ca6c2'
INPUT='2c4f7b85c50bb68871c8ee60e952cbd5ba99860379dadb0ce15ff37ea6095b7f'

def select(index,workload,input_sha256,source,cubin,budget=CAP):
    need(type(budget) is int and 0<budget<=CAP,'selection budget')
    def result(reason,eligible=(),rejected=()):
        return dict(schema='hw-r2.i01.selection.v1',workload=workload,input_sha256=input_sha256,source=source,cubin_sha256=cubin,budget_bytes=budget,reason=reason,candidates=list(eligible),rejected=list(rejected),selected=eligible[0]['case'] if eligible else None,selected_flags=eligible[0]['flags'] if eligible else dict(FLAGS),promotion=False,execution_admitted=False,scope='explicit experimental selection for exact measured fixture; default unchanged; no direct cross-candidate race')
    if source!=SOURCE or cubin!=CUBIN or input_sha256!=INPUT or workload not in ('plain','wiener','sgr'):
        return result('unmeasured_scope_reference')
    eligible=[];rejected=[]
    for case,(_,kind) in CANDIDATES.items():
        if kind!=workload:continue
        rows=[x for x in index['observations'] if x['case']==case and x['phase']=='abba']
        if not rows:rejected.append(dict(case=case,reason='missing_physical_ABBA'));continue
        need(len(rows)==1,'duplicate selection evidence');r=rows[0];w=dict(geometry=[640,384],frames=2,keys=[0],qindex=160,kind='adaptive',workload=kind)
        need(r['source']==source and r['cubin_sha256']==cubin and r['workload']==w and r['output']['input_sha256']==input_sha256 and r['protocol']=='uninstrumented_ABBA' and r['flags']['reference']==FLAGS and not r['eligible_for_default'],'selection evidence identity')
        need(set(r['flags']['candidate'])==set(FLAGS) and r['flags']['candidate']['GPU_AV1_PROFILE_STAGES']=='0','complete uninstrumented configuration')
        a,b=([x['wall_ms'] for x in r['samples'][arm]] for arm in ('reference','candidate'));need(len(a)==len(b)==2 and all(math.isfinite(x) and x>0 for x in a+b),'ABBA timings')
        cap=max(x['device_plus_scratch'] for arm in ('reference','candidate') for x in r['samples'][arm]);need(type(cap) is int and 0<cap<=CAP,'measured resource bound')
        if cap>budget:rejected.append(dict(case=case,reason='measured_bound_exceeds_budget',bound_bytes=cap));continue
        if not max(b)<min(a):rejected.append(dict(case=case,reason='overlap_or_regression'));continue
        need(r['observation']=='candidate_samples_faster','ordering evidence')
        if not case.endswith('serial'):
            stages=[x for x in index['observations'] if x['case']==case and x['phase']=='stages']
            if not stages:rejected.append(dict(case=case,reason='missing_stage_pair'));continue
            need(len(stages)==1,'duplicate stages');s=stages[0]
            need(s['source']==source and s['cubin_sha256']==cubin and s['workload']==w and s['output']==r['output'] and s['protocol']=='instrumented_only' and s['flags']=={arm:dict(f,GPU_AV1_PROFILE_STAGES='1') for arm,f in r['flags'].items()},'stage pair identity')
            stage_cap=max(x['device_plus_scratch'] for arm in ('reference','candidate') for x in s['samples'][arm]);need(type(stage_cap) is int and 0<stage_cap<=CAP,'stage resource bound')
            if stage_cap>budget:rejected.append(dict(case=case,reason='stage_bound_exceeds_budget',bound_bytes=stage_cap));continue
            cap=max(cap,stage_cap)
        eligible.append(dict(case=case,flags=r['flags']['candidate'],artifact=r['artifact'],artifact_sha256=r['artifact_sha256'],observed_median_reduction_pct=100*(1-statistics.median(b)/statistics.median(a)),conservative_observed_reduction_pct=100*(1-max(b)/min(a)),bound_bytes=cap))
    eligible.sort(key=lambda x:(-x['conservative_observed_reduction_pct'],x['bound_bytes'],x['case']))
    return result('measured_experimental_candidate' if eligible else 'no_eligible_candidate_reference',eligible,rejected)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workload',choices=('plain','wiener','sgr'),required=True);p.add_argument('--input-sha256',required=True);p.add_argument('--source-head',required=True);p.add_argument('--source-tree',required=True);p.add_argument('--cubin-sha256',required=True);p.add_argument('--budget-bytes',type=int,default=CAP);a=p.parse_args();print(json.dumps(select(load(),a.workload,a.input_sha256,dict(head=a.source_head,tree=a.source_tree),a.cubin_sha256,a.budget_bytes),indent=2,sort_keys=True))

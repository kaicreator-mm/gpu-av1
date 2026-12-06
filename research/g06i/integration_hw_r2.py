"""I01 matched-baseline integration experiments using the existing physical runner.

Historical comparisons nominate candidates, never select production defaults.
No combination is invented by merging separately measured configurations.
"""
import argparse
import json
from pathlib import Path
from physical_hw_r2 import FLAGS,DAG,execute_plan
from integration_cost_evidence import load,need,CAP

# Distinct complete configurations; the two plain candidates compete on the
# same baseline. Prepared serial intentionally excludes event instrumentation.
CANDIDATES = {
    'i01-plain-child': ('s09-child','plain'),
    'i01-plain-serial': ('s09-serial','plain'),
    'i01-wiener-combined': ('a05-combined','wiener'),
    'i01-sgr-chain': ('a05-sgr-chain','sgr'),
}

def build_plan(case,phase,index,budget=CAP):
    need(case in CANDIDATES and phase in ('abba','stages'),'I01 case/phase')
    need(type(budget) is int and 0<budget<=CAP,'I01 budget')
    need(not(case=='i01-plain-serial' and phase=='stages'),'prepared serial excludes instrumentation')
    source,workload=CANDIDATES[case]
    rows=[r for r in index['observations'] if r['case']==source and r['phase']=='abba']
    need(len(rows)==1,'unique source comparison');r=rows[0]
    need(r['protocol']=='uninstrumented_ABBA' and r['observation']=='candidate_samples_faster' and r['eligible_for_default'] is False,'historical candidate nomination')
    w=r['workload'];need(w==dict(geometry=[640,384],frames=2,keys=[0],qindex=160,kind='adaptive',workload=workload),'exact workload scope')
    candidate=r['flags']['candidate'];need(set(candidate)==set(FLAGS) and candidate['GPU_AV1_PROFILE_STAGES']=='0','complete flags')
    need(max(x['device_plus_scratch'] for x in r['samples']['candidate'])<=budget,'historical resource bound exceeds budget')
    # Budget is a nomination ceiling, not a claim about unexecuted physical
    # configurations. The actual encoder still enforces the 128 MiB hard cap.
    order=['reference','candidate','candidate','reference'] if phase=='abba' else ['reference','candidate']
    cfg={'reference':FLAGS,'candidate':candidate}
    return dict(case=case,phase=phase,workload=workload,geometry=w['geometry'],frames=w['frames'],keys=w['keys'],qindex=w['qindex'],requires_s09_physical=True,promotion=False,
                runs=[dict(arm=a,flags=dict(cfg[a],GPU_AV1_PROFILE_STAGES=str(int(phase=='stages')))) for a in order],
                nomination=dict(case=source,artifact=r['artifact'],artifact_sha256=r['artifact_sha256'],source=r['source'],historical_budget_bytes=budget),
                common_baseline='unoptimized GPU adaptive, reference CPU projection, one worker',
                evidence_scope='synthetic fixed fixture only; new matched comparison required')

def integration_gate(dag):
    need(dag['revision']=='HW-R2' and dag['stage_gate']['S09_physical']=='passed','S09 physical prerequisite')
    tasks={t['id']:t for t in dag['tasks']};need(tasks['A01']['host_acceptance']=='passed_scoped' and tasks['A01']['status']=='completed','A01 host prerequisite')
    need(all(tasks[x]['status']=='completed' and tasks[x]['physical_acceptance']=='passed_scoped' for x in ('A02','A03','A04','A05')),'A physical prerequisites')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--case',choices=CANDIDATES,required=True);p.add_argument('--phase',choices=('abba','stages'),default='abba');p.add_argument('--execute',action='store_true');p.add_argument('--out',type=Path);p.add_argument('--expected-head');p.add_argument('--bin-dir',type=Path);p.add_argument('--decoder-sha256',nargs=2);a=p.parse_args()
    index=load();q=build_plan(a.case,a.phase,index);integration_gate(json.loads(DAG.read_text()))
    if not a.execute:print(json.dumps(q,indent=2,sort_keys=True));return
    need(a.out and a.expected_head and a.bin_dir and a.decoder_sha256,'explicit source/output/decoder pins');execute_plan(q,a)
if __name__=='__main__':main()

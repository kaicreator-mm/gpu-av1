"""Compare completed, bound same-work calibration attempts, never dispatch work.

Only exact-output/semantic-work matches within one algorithm family are ranked.
Resource admission and independent selection/freeze remain outside this module.
"""
import json
from pathlib import Path
from statistics import median
from schedule_portfolio import Knobs, bind_candidate, digest, identity, need
from stream_output import digest_file


# The simple legacy CPU inter algorithm is not the B05 RD portfolio.
def family(route):
    need(route in ('cpu','graph-cpu','graph-sm70'), 'unknown route')
    return 'legacy-cpu' if route == 'cpu' else 'b05-rd'


def inspect_attempt(root, manifest):
    root=Path(root)
    report=json.loads((root/'report.json').read_text())
    need(report['status']=='SCOPED_STREAM_DIAGNOSTIC' and report['dual_decoder_exact'] is True
         and report['product_qualified'] is False, 'completed diagnostic required')
    context=report['context']; scope=manifest['scope']; schedule=context['schedule']
    knobs=Knobs(**schedule['knobs']); cid=schedule['candidate_id']
    need(schedule==bind_candidate(manifest,cid,scope=scope,knobs=knobs), 'schedule drift')
    need(context['source_sha256']==scope['source'] and report['frames']==scope['frames'] and
         context['route']==knobs.route and all(context[k]==v for k,v in schedule['knobs'].items()), 'attempt scope drift')
    need(digest_file(root/'selected.ivf')==report['ivf_sha256'] and
         digest_file(root/'frames.jsonl')==report['ledger_sha256'], 'attempt artifact drift')
    timing=context['encode_timing']; total=timing['wall_ns']; durations=timing['picture_ns']
    need(timing['scope']=='source ingress through committed output drain; excludes build and verification' and
         type(total) is int and total>0 and len(durations)==scope['frames'] and
         all(type(x) is int and x>0 for x in durations) and sum(durations)<=total, 'timing extent')
    # Compare the actual semantic work and selected-reference lineage, not
    # provider/device counters or the I/O/session diagnostic evidence.
    work=[]; keys=[]
    with (root/'frames.jsonl').open() as journal:
        for i,line in enumerate(journal):
            need(i<scope['frames'] and len(line.encode())<=65536,'journal extent')
            row=json.loads(line); e=row['evidence']; p=e['graph_proof']
            need(row['index']==i and type(row['key']) is bool and all(identity(row[k],64) for k in ('packet_sha256','recon_sha256')), 'picture identity')
            if row['key']:keys.append(i)
            if family(knobs.route)=='b05-rd':
                need(p is not None,'missing graph proof')
                projection=p['projection']
                if row['key']:
                    need(projection is None,'key projection')
                    counters=None
                else:
                    names=('regions','evaluated','graph_computes','graph_commits','graph_proofs','graph_retired')
                    counters={k:projection[k] for k in names}
                    need(all(type(x) is int and x>=0 for x in counters.values()) and
                         counters['regions']==300 and 300<=counters['evaluated']<=1200 and
                         (counters['graph_computes'],counters['graph_commits'],counters['graph_proofs'],counters['graph_retired'])==(600,300,900,900),'graph work extent')
            else:
                need(p is None,'legacy route graph drift'); counters=None
            work.append(dict(index=i,key=row['key'],packet=row['packet_sha256'],recon=row['recon_sha256'],bits=row['bits'],
                 lineage={k:e[k] for k in ('generation','selected_slot','selected_index','refresh_slot','reference_sha256','slots')},
                 graph_work=counters))
    need(len(work)==scope['frames'] and keys==report['keys'] and keys[0]==0,'picture count/keys')
    return dict(candidate_id=cid, family=family(knobs.route), work_sha256=digest(work),
                ivf_sha256=report['ivf_sha256'],recon_sha256=report['recon_sha256'],
                wall_ns=total, report_sha256=digest_file(root/'report.json'))


def evaluate(manifest, groups):
    """Three ordered attempts per declared candidate; no favorable subset.

    groups maps candidate IDs to three distinct attempt directories. Ranking
    is advisory, per family, and only over complete identical-work groups.
    """
    rows=manifest['candidates']; ids=[r['candidate_id'] for r in rows]
    need(set(groups)==set(ids) and len(ids)==len(set(ids)),'complete candidate panel required')
    paths=[Path(p).resolve() for cid in ids for p in groups[cid]]
    need(len(paths)==len(set(paths)) and all(len(groups[cid])==3 for cid in ids),'three distinct attempts per candidate')
    panels={}
    for cid in ids:
        attempts=[inspect_attempt(p,manifest) for p in groups[cid]]
        need(all(a['candidate_id']==cid for a in attempts),'candidate attempt mismatch')
        f=attempts[0]['family']; signatures={(a['work_sha256'],a['ivf_sha256'],a['recon_sha256']) for a in attempts}
        need(len(signatures)==1,'within-candidate output/work drift')
        panels.setdefault(f,[]).append(dict(candidate_id=cid,signature=list(next(iter(signatures))),
             median_wall_ns=median(a['wall_ns'] for a in attempts),attempts=attempts))
    result={}
    for f, candidates in panels.items():
        if len({tuple(c['signature']) for c in candidates})!=1:
            result[f]=dict(status='HOLD_DIFFERENT_WORK',candidates=candidates,advisory_candidate=None)
        else:
            ranked=sorted(candidates,key=lambda c:(c['median_wall_ns'],ids.index(c['candidate_id'])))
            result[f]=dict(status='SAME_WORK_DIAGNOSTIC',candidates=ranked,advisory_candidate=ranked[0]['candidate_id'])
    return dict(inventory_id=manifest['inventory_id'],families=result,selected_candidate=None,formal_authority=False)

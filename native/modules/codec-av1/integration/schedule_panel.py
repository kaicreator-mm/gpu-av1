"""Prospective D01 calibration panel: bounded order and exact child commands.

This is a benchmark consumer, not a scheduler or admission authority. The
caller must hold existing V100 shared/project leases and enforce the service
resource envelope. No holdout access, automatic retry, or selected candidate.
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from time import monotonic_ns
from schedule_portfolio import Knobs, bind_candidate, digest, identity, need
from schedule_evaluate import inspect_attempt, evaluate
from stream_output import digest_file


def plan_panel(manifest, *, max_attempts=48):
    scope=manifest['scope'];rows=manifest['candidates']
    need(scope['purpose']=='calibration' and type(max_attempts) is int and 3<=max_attempts<=48,'panel budget/scope')
    need(1<=len(rows)<=16 and 3*len(rows)<=max_attempts,'complete panel budget')
    ids=[r['candidate_id'] for r in rows];need(len(set(ids))==len(ids),'candidate identity')
    for r in rows:bind_candidate(manifest,r['candidate_id'],scope=scope,knobs=Knobs(**r['knobs']))
    # Prospective ordering: forward, reverse, rotated. All candidates occur
    # exactly once per repetition; no result-dependent order or early winner.
    shift=len(ids)//2
    orders=(ids,ids[::-1],ids[shift:]+ids[:shift]);steps=[]
    for rep,order in enumerate(orders,1):
        for cid in order:
            body=dict(ordinal=len(steps),rep=rep,candidate_id=cid,inventory_id=manifest['inventory_id'])
            steps.append(dict(body,attempt_id=digest(body)))
    return dict(inventory_id=manifest['inventory_id'],steps=steps,panel_id=digest(steps),formal_authority=False)


def bind_plan(manifest,panel):
    need(panel==plan_panel(manifest),'panel order drift')


def exact_path(p):
    p=Path(p);need(p.is_absolute() and p==p.resolve(),'absolute canonical path');return p


def command(manifest,panel,step,*,repo,source,build,assets,control,filter_cubin,region_session,resident_window,
            manifest_file,assets_file,out,timeout):
    bind_plan(manifest,panel);need(step in panel['steps'],'unknown attempt')
    r=next(r for r in manifest['candidates'] if r['candidate_id']==step['candidate_id']);k=Knobs(**r['knobs'])
    scope=manifest['scope'];repo,source,build,manifest_file,assets_file,out=map(exact_path,(repo,source,build,manifest_file,assets_file,out))
    need(type(timeout) is int and 1<=timeout<=900,'attempt timeout bound')
    need(out.name==step['attempt_id'] and not out.exists(),'exclusive attempt directory')
    need(json.loads(manifest_file.read_text())==manifest and digest(json.loads(assets_file.read_text()))==scope['assets'],'panel input manifest drift')
    need(source.stat().st_size==scope['frames']*368640 and digest_file(source)==scope['source'],'calibration source drift')
    runner=repo/'native/tests/codec-av1/r5/D01/continuous_cpu.py'
    need(runner.is_file(),'exact runner absent')
    cmd=[sys.executable,'-B',str(runner),'--repo',str(repo),'--input',str(source),'--frames',str(scope['frames']),
         '--build',str(build),'--out',str(out),'--timeout',str(timeout),'--schedule-manifest',str(manifest_file),
         '--schedule-assets',str(assets_file),'--candidate-id',r['candidate_id'],'--protocol-sha',scope['protocol'],*r['arguments']]
    if k.route!='cpu':cmd+=['--assets',str(exact_path(assets)),'--control',str(exact_path(control))]
    if k.route=='graph-sm70':cmd+=['--filter-cubin',str(exact_path(filter_cubin))]
    if k.region_cache:cmd+=['--region-session-lib',str(exact_path(region_session))]
    if k.resident_window!=1:cmd+=['--resident-window-lib',str(exact_path(resident_window))]
    return cmd


def run_panel(manifest,panel,*,root,admit,invoke,command_for):
    """Run one complete panel, stop on first error; external admission mandatory.

    admit(step) must perform the real admission/recheck in the owning service;
    invoke(cmd, log) must execute the command synchronously and return exit code.
    Caller owns lease lifetime and resource accounting, not this module.
    """
    bind_plan(manifest,panel);root=exact_path(root);root.mkdir(mode=0o700)
    def write(path,obj):
        with path.open('x') as f:json.dump(obj,f,sort_keys=True,allow_nan=False);f.flush();os.fsync(f.fileno())
    write(root/'panel.json',panel);groups={r['candidate_id']:[] for r in manifest['candidates']}
    for step in panel['steps']:
        out=root/step['attempt_id'];cmd=command_for(step,out)
        need(type(cmd) is list and all(type(v) is str for v in cmd) and '--out' in cmd and cmd[cmd.index('--out')+1]==str(out),'attempt command binding')
        admit(step);start=monotonic_ns();log=root/(step['attempt_id']+'.log')
        write(root/(step['attempt_id']+'.started.json'),dict(step=step,command=cmd,start_ns=start))
        with log.open('xb') as f:rc=invoke(cmd,f)
        end=monotonic_ns();need(type(rc) is int,'attempt exit domain')
        write(root/(step['attempt_id']+'.exit.json'),dict(step=step,exit_code=rc,elapsed_ns=end-start))
        need(rc==0,'attempt failed; panel stopped')
        report=inspect_attempt(out,manifest);need(report['candidate_id']==step['candidate_id'],'attempt result binding')
        write(root/(step['attempt_id']+'.receipt.json'),dict(step=step,report=report))
        groups[step['candidate_id']].append(out)
    result=evaluate(manifest,groups);write(root/'panel-result.json',result);return result

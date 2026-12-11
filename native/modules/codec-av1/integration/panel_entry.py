"""D01 exact panel entry preparation; external task admission is mandatory.

No holdout access or task activation. The caller must independently verify the
approved task/claim and B00 dependency before calling execute().
"""
import json
import os
import subprocess
from pathlib import Path
from schedule_portfolio import Knobs, bind_runtime, need, digest
from schedule_panel import command, exact_path, bind_plan, run_panel
from stream_output import digest_file
from panel_host import PanelHost, load_witness


def checkout(repo, head):
    repo=exact_path(repo)
    def git(*args):
        return subprocess.check_output(['git','-C',str(repo),*args],text=True,timeout=15).strip()
    need(git('rev-parse','--show-toplevel')==str(repo) and git('rev-parse','HEAD')==head,'exact checkout required')
    need(not git('status','--porcelain','--untracked-files=all'),'checkout drift')
    # Ignored source files can shadow Python imports. All build/output artifacts
    # must be outside this dedicated checkout, including bytecode caches.
    need(not git('ls-files','--others','--ignored','--exclude-standard'),'ignored checkout files')


def route_assets(k, *, build, assets, control, filter_cubin, region_session, resident_window):
    native=digest_file(exact_path(build)/'native.so')
    if k.route=='cpu':return dict(native=native,graph=None)
    a,c=map(exact_path,(assets,control))
    paths=dict(rank=a/'b05-mode.so',graph=a/'graph-build/libr5_region_graph.so',bridge=a/'b04-build/libr5_proposal_bridge.so',entropy=c/'libr5_entropy.so')
    if k.route=='graph-sm70':paths.update(cubin=a/'resident-projection.cubin',resident=a/'graph-build/libr5_resident_projection.so',handoff=a/'graph-build/libr5_frame_handoff.so',filter_cubin=exact_path(filter_cubin))
    if k.region_cache:paths['region_session']=exact_path(region_session)
    if k.resident_window!=1:paths['resident_window']=exact_path(resident_window)
    return dict(native=native,graph={name:digest_file(path) for name,path in paths.items()})


def preflight(manifest,panel,*,repo,source,build,assets,control,filter_cubin,region_session,resident_window,manifest_file,assets_file):
    bind_plan(manifest,panel);scope=manifest['scope'];checkout(repo,scope['head'])
    source=exact_path(source);need(source.stat().st_size==scope['frames']*368640 and digest_file(source)==scope['source'],'calibration source drift')
    need(json.loads(exact_path(manifest_file).read_text())==manifest,'panel manifest drift')
    pinned=json.loads(exact_path(assets_file).read_text());need(digest(pinned)==scope['assets'],'asset manifest drift')
    paths=dict(build=build,assets=assets,control=control,filter_cubin=filter_cubin,region_session=region_session,resident_window=resident_window)
    observed={}
    for row in manifest['candidates']:
        k=Knobs(**row['knobs']);key=k.asset_key()
        if key not in observed:observed[key]=route_assets(k,**paths)
        bind_runtime(manifest,row['candidate_id'],head=scope['head'],protocol=scope['protocol'],source=scope['source'],frames=scope['frames'],assets=pinned,actual_assets=observed[key],knobs=k)
    need(set(pinned)==set(observed),'unused route assets')
    return dict(status='PREFLIGHT_ONLY',panel_id=panel['panel_id'],attempts=len(panel['steps']),assets=observed,formal_authority=False)


def execute(manifest,panel,*,root,witness,timeout,authorize,**paths):
    # authorize is provided by the existing task owner, not by this module.
    # No standalone CLI that can turn a caller-supplied label into authority.
    need(callable(authorize),'external task admission required')
    need(authorize(manifest['scope'],panel['panel_id']) is True,'external task admission refused')
    host=PanelHost(load_witness(witness),timeout=timeout)
    root=exact_path(root);repo=exact_path(paths['repo'])
    need(not root.is_relative_to(repo),'output must be outside checkout')
    # The dedicated service must pin its module search path and provider flags.
    need(os.environ.get('PYTHONPATH')==str(repo/'native/modules/codec-av1/integration'), 'panel module search path')
    need(os.environ.get('OMP_NUM_THREADS')=='1' and os.environ.get('PYTHONDONTWRITEBYTECODE')=='1', 'panel process environment')
    need(os.environ.get('GPU_AV1_EXPERIMENTAL_LOOP_FILTERS')=='1' and os.environ.get('GPU_AV1_EXPERIMENTAL_FILTER_CHAIN')=='1', 'panel filter environment')
    need(all(v=='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_') and k not in ('GPU_AV1_EXPERIMENTAL_LOOP_FILTERS','GPU_AV1_EXPERIMENTAL_FILTER_CHAIN')), 'unexpected experimental provider')
    with host.lease():
        preflight(manifest,panel,**paths)
        def admit(step):
            checkout(repo,manifest['scope']['head']);host.admit(step)
        def cmd(step,out):return command(manifest,panel,step,out=out,timeout=timeout,**paths)
        return run_panel(manifest,panel,root=root,admit=admit,invoke=host.invoke,command_for=cmd)

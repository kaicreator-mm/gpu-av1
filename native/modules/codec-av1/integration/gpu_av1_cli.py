"""Standalone gpu-av1 command, D01 correctness-only preparation.

No FFmpeg encoder registration or external codec fallback. Supports frozen
tuning prefixes and explicitly owner-admitted raw/container files. Current
resource envelope defaults to CPU0; generated multi-lane diagnostic execution
requires an explicit matching physical envelope.
No holdout or formal comparison authority.
"""
import argparse
import hashlib
import json
import os
import fcntl
from pathlib import Path
import sys
import tempfile

from schedule_portfolio import digest, identity, need
from stream_output import digest_file
from wide_gop import FRAME, calibration
from wide_pair import prefix_digest, pin_files
from wide_pipeline import ROUTES, run, stream_groups, long_groups, validate_plan, validate_strategy
from wide_quantizer import supported, check_scope

FIELDS={'schema','tuning_manifest','family','frames','route','assets','graph_pins','filter_pin','gpu_filters'}
SCHEMA='gpu-av1.d01.cli.correctness.v1'
FILE_SCHEMA='gpu-av1.d01.cli.file.v1'
FILE_FIELDS=(FIELDS-{'tuning_manifest','family'})|{'source','source_mode','source_sha256','normalized_sha256','provenance'}
GENERATED_SCHEMA='gpu-av1.d01.cli.generated.v1'
GENERATED_FIELDS=(FILE_FIELDS-{'route'})|{'placement'}
from expanded_executor import SCHEMA as EXPANDED_SCHEMA
FILE_SCHEMAS=(FILE_SCHEMA,GENERATED_SCHEMA,EXPANDED_SCHEMA)


def generated_plan(c,affinity=None):
    from gop_placement import NeutralPlacement, generate
    spec=c['placement']
    need(type(spec) is dict and set(spec)=={'planner','costs','caps'},'generated placement fields')
    for key in ('planner','costs'):
        pin=spec[key]
        from wide_pipeline import check_pin
        check_pin(pin)
    raw=Path(spec['costs']['path']).read_bytes()
    need(hashlib.sha256(raw).hexdigest()==spec['costs']['sha256'],'cost source drift')
    costs=json.loads(raw)
    need(type(costs) is dict and set(costs)=={'schema','lanes'} and costs['schema']==('gpu-av1.d01.conservative-long-lanes.v1' if 'gop' in c else 'gpu-av1.d01.conservative-lanes.v1'),'conservative cost source')
    planner=NeutralPlacement(spec['planner']['path'],spec['planner']['sha256'],gop=c.get('gop'),gpu_sessions=c.get('gpu_sessions',1))
    return generate(c['frames'],costs['lanes'],spec['caps'],planner,
                    cost_source_sha256=spec['costs']['sha256'],affinity=affinity,gop=c.get('gop'),gpu_sessions=c.get('gpu_sessions',1))


def diagnostic_cpus(c,receipt):
    # An opt-in diagnostic envelope only; never changes the original
    # qualification gate. All inventory lanes must be accounted for, even
    # if the neutral planner elects not to use one of them.
    if c['schema']!=GENERATED_SCHEMA:return (0,)
    cpus=tuple(sorted(l['cpu'] for l in receipt['lane_inventory']))
    need(1<=len(cpus)<=4 and len(set(cpus))==len(cpus),'generated CPU inventory')
    if cpus!=(0,):
        requested=os.environ.get('R5_D01_DIAGNOSTIC_CPUS')
        need(requested==','.join(map(str,cpus)),'generated plan requires matching physical CPU admission')
    return cpus


def check_execution_scope(c,plan,receipt,host=None):
    cpus=diagnostic_cpus(c,receipt)
    need(os.sched_getaffinity(0)==set(cpus) and all(l['cpu'] in cpus for l in plan['lanes']),'generated plan requires matching physical CPU admission')
    if c['schema']==GENERATED_SCHEMA:
        caps=receipt['caps']
        if c.get('gpu_sessions',1)>1:
            n=c['gpu_sessions'];need(receipt.get('gpu_sessions')==n and caps['device_bytes']==n<<30 and len(plan['lanes'])==n,'multi GPU execution admission')
        need(caps['cpu_lanes']==len(cpus),'generated plan exceeds admitted CPU scope')
        if host is not None:
            need(caps['host_bytes']<=host['memory_max'] and caps['pinned_bytes']<=1<<30 and caps['task_slots']<=host['pids_max'] and caps['event_slots']<=host['pids_max'],'generated plan exceeds admitted resource scope')
            need(host['affinity']==list(cpus),'generated physical affinity drift')
    return cpus


def read_config(path,sha):
    p=Path(path);need(identity(sha,64),'manifest SHA256')
    data=p.read_bytes();need(hashlib.sha256(data).hexdigest()==sha,'manifest drift')
    c=json.loads(data)
    need(type(c) is dict and c.get('schema') in (SCHEMA,*FILE_SCHEMAS),'CLI manifest scope')
    if c['schema']==EXPANDED_SCHEMA:
        from expanded_executor import validate
        return validate(c)
    if c['schema']==SCHEMA:
        need(set(c)==FIELDS and type(c['family']) is str and type(c['frames']) is int and 8<=c['frames']<=360,'calibration scope')
    else:
        need(set(c)-{'qindex','gop','batch_score','entropy_pin','coeff_pin','cost_pin','resident_score','shared_source','compact_prediction','byte_pixels','cpu_projection','motion_trials','anchor_reuse','leaf_reuse','motion_dedup','leaf_metadata','gpu_sessions','stream_ordered_io','key_rd_scale','inter_rd_scale'}==(GENERATED_FIELDS if c['schema']==GENERATED_SCHEMA else FILE_FIELDS) and c['provenance'] in ('synthetic','owner_supplied_nonholdout'),'file manifest scope')
        stream_groups(c['frames'])
        q=c.get('qindex',208);need(supported(q),'CLI qindex scope')
        if 'gop' in c:
            need(c['schema'] in FILE_SCHEMAS and type(c['gop']) is int and c['gop']==120 and (8<=c['frames']<=120 or c['frames'] in (240,360)) and c['source_mode']=='raw' and (c['schema']==GENERATED_SCHEMA or c['route'] in ('rolling-cpu','rolling-sm70','rolling-motion')) and c['graph_pins'] is None and c['filter_pin'] is None and c['gpu_filters'] is False,'persistent CLI scope')
        need(type(c.get('batch_score',False)) is bool and (not c.get('batch_score') or c.get('gop')==120 and (c['schema']==GENERATED_SCHEMA or c['route']=='rolling-motion')),'CLI batch scope')
        need(type(c.get('gpu_sessions',1)) is int and (c.get('gpu_sessions',1)==1 or c.get('gpu_sessions') in (2,3) and c['schema']==GENERATED_SCHEMA and c.get('gop')==120 and c['frames'] in (240,360) and c['frames']>=120*c['gpu_sessions'] and c.get('batch_score') is True and c.get('resident_score') is True and c.get('motion_trials') is True and c.get('stream_ordered_io') is True),'CLI dual GPU scope')
        from key_rd_policy import check_key_rd
        check_key_rd(c.get('key_rd_scale',1),c.get('qindex',208),c.get('gop'),c.get('inter_rd_scale',1))
        need(c.get('key_rd_scale',1)==1 or c.get('anchor_reuse') is True and c.get('stream_ordered_io') is True,'CLI Q8 key RD provider scope')
        need(type(c.get('stream_ordered_io',False)) is bool and (not c.get('stream_ordered_io') or c.get('resident_score') is True),'CLI ordered IO scope')
        need(type(c.get('leaf_metadata',False)) is bool and (not c.get('leaf_metadata') or c.get('leaf_reuse') is True and c.get('anchor_reuse') is True),'CLI leaf metadata scope')
        need(type(c.get('motion_dedup',False)) is bool and (not c.get('motion_dedup') or c.get('leaf_reuse') is True),'CLI motion dedup scope')
        need(type(c.get('leaf_reuse',False)) is bool and (not c.get('leaf_reuse') or c.get('motion_trials') is True),'CLI leaf reuse scope')
        need(type(c.get('anchor_reuse',False)) is bool and (not c.get('anchor_reuse') or c.get('byte_pixels') is True and c.get('gop')==120),'CLI anchor reuse scope')
        need(type(c.get('motion_trials',False)) is bool and (not c.get('motion_trials') or c.get('resident_score') is True and c.get('byte_pixels') is True),'CLI motion trials scope')
        need(c.get('cpu_projection','reference') in ('reference','avx2') and ('cpu_projection' not in c or c.get('gop')==120),'CLI CPU projection scope')
        need(type(c.get('byte_pixels',False)) is bool and (not c.get('byte_pixels') or c.get('gop')==120),'CLI byte pixels scope')
        need(type(c.get('compact_prediction',False)) is bool and (not c.get('compact_prediction') or c.get('shared_source') is True),'CLI compact prediction scope')
        need(type(c.get('shared_source',False)) is bool and (not c.get('shared_source') or c.get('resident_score') is True),'CLI shared source scope')
        need(type(c.get('resident_score',False)) is bool and (not c.get('resident_score') or c.get('batch_score') is True),'CLI resident score scope')
        need(c['source_mode'] in ('raw','demux') and identity(c['source_sha256'],64) and identity(c['normalized_sha256'],64),'file source identity')
        need(type(c['source']) is str and Path(c['source']).is_absolute(),'absolute source path')
        need(c['source_mode']!='raw' or c['source_sha256']==c['normalized_sha256'],'raw input identity')
    if c['schema']!=GENERATED_SCHEMA:need(c['route'] in ROUTES,'explicit route')
    need(type(c['gpu_filters']) is bool,'explicit GPU filter selection')
    return c


def preflight(c):
    if c['schema']==EXPANDED_SCHEMA:
        from expanded_executor import preflight as expanded_preflight
        return expanded_preflight(c)
    if c['schema']==SCHEMA:
        source,lineage=calibration(c['tuning_manifest'],c['family'],c['frames'])
    else:
        source=Path(c['source'])
        need(source.resolve()==source and source.is_file(),'exact source file')
        need(digest_file(source)==c['source_sha256'],'file source drift')
        if c['source_mode']=='raw':need(source.stat().st_size==c['frames']*FRAME,'raw file extent')
        lineage=dict(source_sha256=c['source_sha256'],normalized_sha256=c['normalized_sha256'],
                     provenance=c['provenance'],source_mode=c['source_mode'],frames=c['frames'])
    if c['schema']==GENERATED_SCHEMA:
        plan,receipt=generated_plan(c)
        lineage['gop_placement']=receipt
    else:
        plan=dict(lanes=[dict(cpu=0,route=c['route'])],placements=[0]*len(long_groups(c['frames']) if 'gop' in c else stream_groups(c['frames'])))
        validate_plan(plan,c['frames'],{0},gop=c.get('gop'))
    strategy=validate_strategy(plan,c['graph_pins'],c['filter_pin'],c['gpu_filters'])
    check_scope(c.get('qindex',208),frontier=any(l['route']=='rolling-frontier' for l in plan['lanes']),**strategy)
    need(not c.get('batch_score') or any(l['route']=='rolling-motion' for l in plan['lanes']) and all(l['route'] in ('rolling-cpu','rolling-motion') for l in plan['lanes']),'CLI batch plan')
    if c.get('entropy_pin') is not None:
        need(c.get('gop')==120,'native entropy fixed GOP scope')
        from wide_pipeline import check_pin
        check_pin(c['entropy_pin'])
    if c.get('coeff_pin') is not None:
        need(c.get('gop')==120,'native coefficient fixed GOP scope')
        from wide_pipeline import check_pin
        check_pin(c['coeff_pin'])
    if c.get('cost_pin') is not None:
        need(c.get('gop')==120 and c.get('coeff_pin') is None,'native cost fixed GOP scope')
        from wide_pipeline import check_pin
        check_pin(c['cost_pin'])
    pin_files(c['assets'])
    return source,lineage,plan,strategy


class Prefix:
    def __init__(self,stream,frames):
        self.stream=stream;self.left=frames*FRAME
    def read(self,n):
        if not self.left:return b''
        data=self.stream.read(min(n,self.left))
        need(len(data)==min(n,self.left),'calibration source truncated')
        self.left-=len(data);return data


def execute_scoped(c,output,*,authorize):
    # External owner is still responsible for selecting the approved task.
    need(callable(authorize) and authorize(digest(c)) is True,'external task admission required')
    source,lineage,plan,strategy=preflight(c)
    check_execution_scope(c,plan,lineage.get('gop_placement'))
    need(os.environ.get('OMP_NUM_THREADS')=='1','scoped CLI environment')
    need(not any(v!='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_')),'unexpected provider flags')
    if c['schema']==EXPANDED_SCHEMA:
        from expanded_executor import run as expanded_run
        return expanded_run(c,output,context=dict(cli_manifest_id=digest(c)),authorize=authorize)
    if c['schema'] in FILE_SCHEMAS:
        from wide_pipeline_entry import execute
        return execute(source=source,out=output,frames=c['frames'],source_sha256=c['source_sha256'],
                       normalized_sha256=c['normalized_sha256'],source_mode=c['source_mode'],plan=plan,assets=c['assets'],
                       context=dict(cli_manifest_id=digest(c),input_lineage=lineage,formal_authority=False),
                       authorize=lambda p,ctx:p==plan and ctx['cli_manifest_id']==digest(c),qindex=c.get('qindex',208),batch_score=c.get('batch_score',False),entropy_pin=c.get('entropy_pin'),coeff_pin=c.get('coeff_pin'),cost_pin=c.get('cost_pin'),resident_score=c.get('resident_score',False),shared_source=c.get('shared_source',False),compact_prediction=c.get('compact_prediction',False),byte_pixels=c.get('byte_pixels',False),cpu_projection=c.get('cpu_projection','reference'),motion_trials=c.get('motion_trials',False),anchor_reuse=c.get('anchor_reuse',False),leaf_reuse=c.get('leaf_reuse',False),motion_dedup=c.get('motion_dedup',False),leaf_metadata=c.get('leaf_metadata',False),gpu_sessions=c.get('gpu_sessions',1),stream_ordered_io=c.get('stream_ordered_io',False),key_rd_scale=c.get('key_rd_scale',1),inter_rd_scale=c.get('inter_rd_scale',1),**({'gop':c['gop']} if 'gop' in c else {}),**strategy)
    expected=prefix_digest(source,c['frames'])
    from codec_aligned import edge_pad
    with source.open('rb') as f:
        result=run(Prefix(f,c['frames']),output,frames=c['frames'],plan=plan,assets=c['assets'],
                   context=dict(cli_manifest_id=digest(c),calibration=lineage,formal_authority=False),
                   pad=lambda shown:edge_pad(shown,(1920,1080)),expected_source_sha256=expected,**strategy)
    need(digest_file(source)==lineage['parent_sha256'],'calibration source drift')
    return result


def scoped_service(manifest,sha,output,witness,*,input_path=None):
    """Owner service entry; no formal benchmark or holdout authority.

    The exact manifest hash must have been bound by the calling service.
    This is a logical owner boundary, not a security sandbox against the
    same Unix user. Resource admission is independently enforced below.
    """
    from panel_host import PanelHost, load_witness
    need(os.environ.get('R5_D01_SCOPED_MANIFEST_SHA256')==sha,'owner service manifest binding required')
    output=Path(output).absolute()
    need(output.parent.is_dir() and not output.exists(),'fresh CLI output path')
    c=read_config(manifest,sha)
    source,lineage,plan,_=preflight(c)
    if c['schema'] in FILE_SCHEMAS:
        need(input_path is not None and Path(input_path).resolve()==source,'input path must match admitted manifest')
        need(output.suffix.lower()=='.ivf','only IVF output admitted')
        need(output!=source,'input/output alias')
    else:need(input_path is None,'tuning source is fixed by manifest')
    long_frames=c['frames'] if c.get('gop')==120 and c['frames'] in (240,360) else None
    service_timeout=900 if long_frames is None else 900*(long_frames//120)+300
    if c['schema']==GENERATED_SCHEMA:
        cpus=check_execution_scope(c,plan,lineage['gop_placement'])
        host=PanelHost(load_witness(witness),timeout=service_timeout,diagnostic_cpus=cpus if cpus!=(0,) else None,scoped_long_frames=long_frames,gpu_budget=(c['gpu_sessions'],c['gpu_sessions']<<30) if c.get('gpu_sessions',1)>1 else None)
    else:host=PanelHost(load_witness(witness),timeout=service_timeout,scoped_long_frames=long_frames)
    # Child may write selected.ivf inside private staging only. Publish
    # complete output directory only after the resource monitor succeeds.
    stage=Path(tempfile.mkdtemp(prefix='.gpu-av1-stage-',dir=output.parent))
    with host.lease():
        host.admit(dict(cli_manifest_id=digest(c),scope=c['schema'],service_timeout=service_timeout))
        if c['schema']==GENERATED_SCHEMA:
            from panel_host import cgroup
            check_execution_scope(c,plan,lineage['gop_placement'],cgroup())
        cmd=[sys.executable,'-B',str(Path(__file__).resolve()),'_worker',
             '--manifest',str(Path(manifest).absolute()),'--manifest-sha256',sha,
             '--out',str(stage/'encode'),'--parent',str(os.getpid())]
        with (stage/'encode.log').open('xb') as log:host.invoke(cmd,log)
        resource=json.loads((stage/'encode.resource.json').read_text())
        need(resource['status']=='SCOPED_RESOURCE_PASS' and resource['exit_code']==0 and
             resource['step']['cli_manifest_id']==digest(c),'CLI resource receipt')
        need(digest_file(Path(manifest))==sha and not output.exists(),'manifest or output drift')
        result=json.loads((stage/'encode'/'report.json').read_text())
        need(result['dual_decoder_exact'] is True and result['product_qualified'] is False,'CLI output proof')
        need(digest_file(stage/'encode'/'selected.ivf')==result['ivf_sha256'] and
             digest_file(stage/'encode'/'frames.jsonl')==result['ledger_sha256'] and
             result['context']['cli_manifest_id']==digest(c) and result['frames']==c['frames'],'CLI output identity')
        if c['schema']==EXPANDED_SCHEMA:
            from expanded_executor import verify_receipt
            verify_receipt(result,c,plan)
        if 'qindex' in c:need(result['context']['qindex']==c['qindex'],'CLI qindex proof')
        if c.get('cost_pin') is not None:need(result['context']['cost_pin']==c['cost_pin'],'CLI cost proof')
        if c.get('coeff_pin') is not None:need(result['context']['coeff_pin']==c['coeff_pin'],'CLI coefficient proof')
        if c.get('entropy_pin') is not None:need(result['context']['entropy_pin']==c['entropy_pin'],'CLI entropy proof')
        need(result['context'].get('key_rd_scale',1)==c.get('key_rd_scale',1) and result['context'].get('inter_rd_scale',1)==c.get('inter_rd_scale',1),'CLI Q8 key RD identity')
        if c.get('stream_ordered_io'):need(result['context']['stream_ordered_io'] is True,'CLI ordered IO proof')
        if c.get('gpu_sessions',1)>1:
            n=c['gpu_sessions'];need(result['context']['gpu_sessions']==n and result['context']['peak_inflight_gops']==n and resource['gpu_window']['peak_processes']==n,'multi GPU observed concurrency proof')
        if c.get('leaf_metadata'):need(result['context']['leaf_metadata'] is True,'CLI leaf metadata proof')
        if c.get('motion_dedup'):need(result['context']['motion_dedup'] is True,'CLI motion dedup proof')
        if c.get('leaf_reuse'):need(result['context']['leaf_reuse'] is True,'CLI leaf reuse proof')
        if c.get('anchor_reuse'):need(result['context']['anchor_reuse'] is True,'CLI anchor reuse proof')
        if c.get('motion_trials'):need(result['context']['motion_trials'] is True,'CLI motion trials proof')
        if 'cpu_projection' in c:need(result['context']['cpu_projection']==c['cpu_projection'],'CLI CPU projection proof')
        if c.get('byte_pixels'):need(result['context']['byte_pixels'] is True,'CLI byte pixels proof')
        if c.get('compact_prediction'):need(result['context']['compact_prediction'] is True,'CLI compact prediction proof')
        if c.get('shared_source'):need(result['context']['shared_source'] is True,'CLI shared source proof')
        if c.get('resident_score'):need(result['context']['resident_score'] is True,'CLI resident proof')
        if c.get('batch_score'):need(result['context']['batch_score'] is True,'CLI batch proof')
        if 'gop' in c:need(result['context']['gop']==120 and result['keys']==list(range(0,c['frames'],120)) and result['context']['plan_id']==digest(plan),'persistent CLI GOP proof')
        if c['schema']==GENERATED_SCHEMA:
            need(result['context']['plan_id']==digest(plan) and result['context']['input_lineage']['gop_placement']==lineage['gop_placement'],'generated execution plan drift')
        if c['schema'] in FILE_SCHEMAS:
            # Same filesystem, exclusive link. Keep the unique evidence
            # directory (including resource receipt) next to the output.
            os.link(stage/'encode'/'selected.ivf',output)
            receipt=stage/'encode'/'report.json';published=output
        else:
            stage.rename(output)
            receipt=output/'encode'/'report.json';published=output/'encode'/'selected.ivf'
    return dict(status='SCOPED_CLI_COMPLETE',output=str(published),receipt=str(receipt),formal_authority=False)


def owner_worker(c,sha,parent,out):
    from panel_host import cgroup, check_limits, SHARED, PROJECT
    need(os.getppid()==parent and os.environ.get('R5_D01_SCOPED_MANIFEST_SHA256')==sha,'owner worker binding')
    if c['schema']==GENERATED_SCHEMA:
        _,receipt=generated_plan(c)
        cpus=diagnostic_cpus(c,receipt)
        check_limits(cgroup(),cpus=cpus)
    else:check_limits(cgroup())
    # Verify that another process already holds both existing lease inodes.
    # No claim of authentication against privileged users; no lease creation.
    for path in (SHARED,PROJECT):
        with path.open('r+') as f:
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:pass
            else:raise ValueError('owner lease not held')
    return execute_scoped(c,out,authorize=lambda x:x==digest(c))


def main(argv=None,*,authorize=None):
    p=argparse.ArgumentParser(prog='gpu-av1',description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    for name in ('inspect','encode','_worker'):
        a=sub.add_parser(name);a.add_argument('--manifest',type=Path,required=True);a.add_argument('--manifest-sha256',required=True)
        if name!='inspect':a.add_argument('-o','--out',type=Path,required=True)
        if name=='encode':
            a.add_argument('--witness',type=Path)
            a.add_argument('-i','--input',type=Path)
        if name=='_worker':a.add_argument('--parent',type=int,required=True)
    a=p.parse_args(argv)
    try:
        c=read_config(a.manifest,a.manifest_sha256)
        if a.command=='inspect':
            _,lineage,plan,strategy=preflight(c)
            result=dict(status='PREFLIGHT_ONLY',manifest_id=digest(c),calibration=lineage,plan=plan,strategy=strategy,formal_authority=False)
        elif a.command=='_worker':
            result=owner_worker(c,a.manifest_sha256,a.parent,a.out)
        elif callable(authorize):
            need(c['schema']==SCHEMA,'file publication requires owner service')
            result=execute_scoped(c,a.out,authorize=authorize)
        else:
            need(a.witness is not None,'encode requires an admitted owner service and witness')
            result=scoped_service(a.manifest,a.manifest_sha256,a.out,a.witness,input_path=a.input)
        print(json.dumps(result,sort_keys=True));return 0
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print('gpu-av1: '+str(exc),file=sys.stderr);return 1


if __name__=='__main__':sys.exit(main())

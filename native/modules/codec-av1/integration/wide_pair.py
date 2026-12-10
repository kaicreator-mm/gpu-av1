"""One scoped inherited 1080p CPU/SM70 pair, not D01 task admission.
Run only in the existing exclusive V100 resource service, with explicit pins.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from schedule_portfolio import need, identity
from stream_output import digest_file
from wide_gop import calibration, native_encoder, stitch, FRAME, groups


def prefix_digest(path, frames):
    groups(frames)
    h=hashlib.sha256()
    with path.open('rb') as f:
        for _ in range(frames):
            b=f.read(FRAME);need(len(b)==FRAME,'prefix extent');h.update(b)
    return h.hexdigest()


def pin_files(pins):
    need(type(pins) is dict and set(pins)=={'native','motion','cubin','ffmpeg','ffprobe'},'exact wide asset roles')
    paths={}
    for name,entry in pins.items():
        need(type(entry) is dict and set(entry)=={'path','sha256'} and identity(entry['sha256'],64),'wide asset pin')
        p=Path(entry['path']);need(p.is_absolute() and p.resolve()==p and p.is_file(),'wide asset path')
        need(digest_file(p)==entry['sha256'],'wide asset drift: '+name);paths[name]=p
    for name in ('ffmpeg','ffprobe'):
        need(Path(shutil.which(name)).resolve()==paths[name],'decoder path drift')
    return paths


def run_route(manifest,family,frames,pins,out,route,*,timeout=120):
    need(route in ('cpu','sm70'),'explicit wide route')
    need(not any(v!='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_')),'wide baseline experimental flags')
    need(os.environ.get('OMP_NUM_THREADS')=='1' and os.sched_getaffinity(0)=={0},'wide baseline CPU scope')
    paths=pin_files(pins);source,lineage=calibration(manifest,family,frames)
    expected=prefix_digest(source,frames)
    encoder,pad=native_encoder(paths['native'],paths['motion'],paths['cubin'].read_bytes() if route=='sm70' else None)
    with source.open('rb') as f:
        r=stitch(f,out,frames=frames,context=dict(calibration=lineage,expected_prefix_sha256=expected,assets=pins),encode=encoder,pad=pad,gpu=route=='sm70',timeout=timeout)
    need(r['context']['source_prefix_sha256']==expected and prefix_digest(source,frames)==expected,'wide source prefix drift')
    pin_files(pins)
    return r


def read_attempt(root):
    root=Path(root);r=json.loads((root/'report.json').read_text());c=r['context'];n=r['frames'];sizes=groups(n)
    need(r['dual_decoder_exact'] is True and r['product_qualified'] is False and c['gop_sizes']==sizes,'wide attempt authority/extent')
    need(digest_file(root/'selected.ivf')==r['ivf_sha256'] and digest_file(root/'frames.jsonl')==r['ledger_sha256'],'wide artifact drift')
    rows=[json.loads(x) for x in (root/'frames.jsonl').read_text().splitlines()];need(len(rows)==n,'wide journal extent')
    logical=[];i=0;ac=0;keys=[]
    for g,size in enumerate(sizes):
        p=root/f'gop-{g:03d}.json';h=digest_file(p);rec=json.loads(p.read_text());d=rec['metrics']['device']
        need((rec['gop'],rec['first'],rec['frames'])==(g,i,size),'wide GOP identity')
        need(len(rec['ledger']['frames'])==size,'wide GOP ledger')
        if c['route']=='legacy-wide-gpu':
            need(d is not None and d['context_destroyed'] is True and not d['cleanup_errors'] and type(d['ac']) is int and d['ac']>0,'wide GPU proof');ac+=d['ac']
        else:need(c['route']=='legacy-wide-cpu' and d is None,'wide CPU proof')
        keys.append(i)
        for j in range(size):
            row=rows[i];e=row['evidence'];need(row['index']==i and row['key'] is (j==0) and e==dict(gop=g,local_index=j,gop_receipt_sha256=h),'wide journal binding')
            logical.append({k:row[k] for k in ('index','key','packet_sha256','recon_sha256','bits')});i+=1
    need(keys==r['keys'] and c['expected_prefix_sha256']==c['source_prefix_sha256'],'wide source/key binding')
    need(type(c['wall_ns']) is int and c['wall_ns']>0,'wide timing')
    return r,logical,ac


def compare_pair(cpu,gpu):
    a,al,ac=read_attempt(cpu);b,bl,bc=read_attempt(gpu);x,y=a['context'],b['context']
    need(x['route']=='legacy-wide-cpu' and y['route']=='legacy-wide-gpu' and ac==0 and bc>0,'wide route evidence')
    need(all(x[k]==y[k] for k in ('calibration','source_prefix_sha256','assets','qindex','gop_sizes','profile')),'wide same input/work scope')
    need(al==bl and all(a[k]==b[k] for k in ('frames','keys','ivf_sha256','recon_sha256')),'wide output parity')
    return dict(status='SCOPED_INHERITED_WIDE_PAIR_ONLY',frames=a['frames'],ivf_sha256=a['ivf_sha256'],recon_sha256=a['recon_sha256'],gpu_ac=bc,cpu_wall_ns=x['wall_ns'],gpu_wall_ns=y['wall_ns'],formal_authority=False,rolling_graph=False)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--family',required=True);p.add_argument('--frames',type=int,required=True);p.add_argument('--pins',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--route',choices=('cpu','sm70'),required=True)
    a=p.parse_args();print(json.dumps(run_route(json.loads(a.manifest.read_text()),a.family,a.frames,json.loads(a.pins.read_text()),a.out,a.route)))

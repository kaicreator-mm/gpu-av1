"""B00 sustained full-BBB successor at the historical P10/CRF36 workpoint.
16-thread matrix configuration; separate transcode timing, not raw encode timing.
No anchor selection, product acceptance, or retrospective HOLD promotion.
"""
import fcntl
import hashlib
import json
import os
import socket
import threading
import time
from pathlib import Path

from benchmark_core import need, sha256
from formal_matrix_runner import cgroup, check_limits, gpu_idle, write
from host_resource_gate import snapshot, admit_host
from lease_admission import acquire_shared
from resource_policy import formal_host_window, OWNER_RESOURCE_REF
from source_admission import pin_tools
from full_clip_pipeline import execute

ROOT = Path(__file__).resolve().parent
BASE = Path('/home/cc/build/hw-r5-r5')
PINS = BASE/'b00-source.jT7wfr/tools.json'
MATRIX = BASE/'b00-recovery-stage.Mbg0Kl/successor/matrix-summary.json'
SOURCE = Path('/home/cc/media/hw-r5-r5-b00-tuning/bbb-full.mp4')
SOURCE_RECEIPT = BASE/'b00-source-demux.L93HRh/bbb-proof/receipt.json'
BLOBS = {
    'formal_matrix_runner.py':'a65ae34fccbd1fd177d0b7f26a58b3a58f75a46a',
    'benchmark_core.py':'515993a9993849255fd8b19a76d8eab84a6d5e99',
    'host_resource_gate.py':'47ce952db73c85349b50335b59175fb93c2b3144',
    'resource_policy.py':'b3139bbe1179f90a24a222cb3898d56ab47c5568',
    'lease_admission.py':'1b583fdff400bbc182dc1f6b98e46f2ab9ef5ead',
    'source_admission.py':'a22232d4e7a0416ea34e5987d2e59e68744ec87d',
    'ivf_audit.py':'9e8f5e59b6854fee1b94ce13a1c2b7f10bb975d2',
    'gop_audit.py':'dabc19e3eba822299f1c6ed9167edcfb61570b2c',
    'full_clip_pipeline.py':'da597fe8ad142916091b2d19a3f190845ffbfda0',
    'streaming_quality.py':'4a65d61f07a2638107837010289e60ecf1b3a4e4',
    'streaming_dual_decode.py':'a76eac7eadd417a37d84dd95c4097a2b9bbeaf5f',
}

def verify_inputs():
    for n,h in BLOBS.items():
        b=(ROOT/n).read_bytes()
        need(hashlib.sha1(('blob %d'%len(b)).encode()+b'\0'+b).hexdigest()==h,'source blob drift: '+n)
    need(sha256(PINS)=='e04a74f77526b4f6eaa64bc53e41b8ce68430601255fc35d45539aac86fc42c2','tool pin drift')
    need(sha256(MATRIX)=='f0d09e5c863855f1ad728de89f09923cd4a910a56b86b911c78cdc9b54e38761','matrix drift')
    need(sha256(SOURCE_RECEIPT)=='d406dd00d6191fc62ef4a2f29d51b1351860d5a5870fe307641bca47a321e130','source receipt drift')
    return json.loads(PINS.read_text())

def main():
    need(socket.gethostname().split('.')[0]=='cc','wrong host')
    need(not (ROOT/'full-actual').exists(),'no automatic retry')
    pins=verify_inputs();ff='/usr/bin/ffmpeg';fp='/usr/bin/ffprobe'
    with (BASE.parent.parent/'.cache/v100-shared-lease/lease.lock').open('r+') as shared, (BASE.parent/'gpu-av1-physical.lock').open('r+') as project:
        waited=acquire_shared(shared,300);fcntl.flock(project,fcntl.LOCK_EX|fcntl.LOCK_NB)
        gpu_idle();limits=cgroup();check_limits(limits)
        first=snapshot();admit_host(first,host_bytes=limits['memory_max'],pinned_bytes=0,threads=16)
        need(pin_tools(ff,fp)==pins,'toolchain drift')
        write(ROOT/'full-scope.json',dict(status='PROSPECTIVE_FULL_CLIP_WITNESS_ONLY',anchor_selected=False,
            matrix_summary_sha256=sha256(MATRIX),arm='svt-p10',effective_preset=10,crf=36,threads=16,
            frames=19036,geometry=[1920,1080],fps=30,gop=120,admission_wait_ns=waited,
            owner_resource_ref=OWNER_RESOURCE_REF,reason='retain historical full-clip P10/CRF36 point; use matrix thread count'))
        samples=[first];errors=[];stop=threading.Event()
        def monitor():
            while not stop.wait(1):
                try:samples.append(snapshot())
                except Exception as e:errors.append(str(e));return
        t=threading.Thread(target=monitor,daemon=True);t.start()
        start=time.perf_counter_ns();result=None;status='HOLD'
        try:
            print('FULL_BBB_SUCCESSOR_START 19036 frames P10 CRF36 threads16',flush=True)
            result=execute(ff,fp,SOURCE,SOURCE_RECEIPT,ROOT/'full-actual',frames=19036,fps=30,width=1920,height=1080,
                gop=120,threads=16,arm='svt-p10',crf=36,timeout=1800,
                source_sha256='ae51005850b0ff757fe60c3dd7a12d754d3cd2397d87d939b55235e457f97658',
                ffmpeg_sha256=pins[ff]['sha256'],ffprobe_sha256=pins[fp]['sha256'])
            need(pin_tools(ff,fp)==pins,'toolchain drift');gpu_idle();status='PIPELINE_COMPLETE'
        finally:
            stop.set();t.join();samples.append(snapshot())
            write(ROOT/'full-resource.json',dict(status=status,samples=samples,monitor_errors=errors,
                cgroup=cgroup(),wall_ns=time.perf_counter_ns()-start))
        need(not errors,'monitor error');window=formal_host_window(samples);after=cgroup();check_limits(after)
        need(all(after[k]==limits[k] for k in ('memory_max','swap_max','pids_max','affinity')),'cgroup drift')
        write(ROOT/'full-envelope.json',dict(status='SCOPED_FULL_CLIP_WITNESS',formal_authority=False,anchor_selected=False,
            owner_resource_ref=OWNER_RESOURCE_REF,scope_sha256=sha256(ROOT/'full-scope.json'),host_window=window,cgroup=after,
            receipt_sha256=sha256(ROOT/'full-actual/receipt.json'),result=result))
        print('FULL_BBB_SUCCESSOR_PASS',result['frames'],result['transcode_fps'],result['psnr_db'],result['ssim'],flush=True)

if __name__=='__main__':main()

#!/usr/bin/env bash
# D01 same-work scoped diagnostic. No formal B00/holdout authority.
set -euo pipefail
D=$(cd -- "$(dirname -- "$0")" && pwd)
R=/home/cc/build/hw-r5-r5/c02-rolling.OyUEN8
A=/home/cc/build/hw-r5-r5/b05-original.3pculy
L=/home/cc/build/hw-r5-r5/d01-profile-d903fd0/libr5_d01_region_session.so
F=/home/cc/build/hw-r5-r5/b06-actual.kg0JqG/filter-sm70.cubin
BASE=/home/cc/build/hw-r5-r5/d01-cpu-diag-4829c2b-r12g/cold
cd "$D"
[[ $(hostname -s) == cc && $(id -un) == cc ]]
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1
export PYTHONPATH="$D:$R/native/modules/codec-av1/semantic/long_gop:$R/native/modules/codec-av1/physical/rd:$R/native/modules/codec-av1/algorithms/mode:$R/native/modules/codec-av1/algorithms/filter:$R/native/tests/codec-av1/r5/B04:$R/native/tests/codec-av1/r5/C01:$R/research/g06f/f02:$R/research/g06i"
python3 -B - <<'PY'
import hashlib,json,pathlib
m=json.loads(pathlib.Path('source-manifest.json').read_text())
assert m['head']=='70f2a194b5d7fb164067324f053accd32fd6d8f1'
for n,h in m['files'].items():
 b=pathlib.Path(n).read_bytes();assert hashlib.sha1(('blob %d'%len(b)).encode()+bytes([0])+b).hexdigest()==h,n
PY
printf '%s  %s\n' 4c0ea2f862225658d501e5f7464e244a76bbc278bda91cbe6067c6fd14454a41 "$L" | sha256sum -c -
args=(--repo "$R" --input "$R/fixed18.yuv" --frames 18 --build "$R/legacy-long" --assets "$A" --control "$R/control" --region-session-lib "$L" --region-cache --timeout 60)
if [[ ${1-} == --sm70 ]]; then
    exec 8>/home/cc/.cache/v100-shared-lease/lease.lock
    flock -n 8 || { echo SHARED_LEASE_BUSY; exit 77; }
    exec 9>/home/cc/build/gpu-av1-physical.lock
    flock -n 9 || exit 77
    [[ -z $(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits) ]] || exit 77
    printf '%s  %s\n' 2705518ea08d4e6ceb14a5619313faae84df23867dd61b6331d2047a0522be49 "$F" | sha256sum -c -
    export GPU_AV1_EXPERIMENTAL_LOOP_FILTERS=1 GPU_AV1_EXPERIMENTAL_FILTER_CHAIN=1
    python3 -u continuous_cpu.py "${args[@]}" --route graph-sm70 --filter-cubin "$F" --rd-reuse --out sm70 >sm70.log 2>&1
    cmp "$BASE/selected.ivf" sm70/selected.ivf
    python3 -B - "$BASE" <<'PY'
import json,pathlib,sys
p=pathlib.Path(sys.argv[1]);q=pathlib.Path('sm70')
a,b=[json.loads((r/'report.json').read_text()) for r in (p,q)]
for k in ('ivf_sha256','recon_sha256','keys','frames','dual_decoder_exact'):assert a[k]==b[k],k
assert b['dual_decoder_exact'] is True
for x,y in zip((p/'frames.jsonl').read_text().splitlines(),(q/'frames.jsonl').read_text().splitlines(),strict=True):
 x,y=map(json.loads,(x,y));g=y['evidence']['graph_proof'];f=g.pop('filter_device');assert f['context_destroyed'] and not f['cleanup_errors'] and f['ac']==0
 x['evidence']['graph_proof'].pop('filter_device')
 if not y['key']:
  d=g['projection'].pop('device');h=g['projection'].pop('handoff');assert d['closed']==1 and d['waves']==300 and h['context_destroyed']==1
  x['evidence']['graph_proof']['projection'].pop('device');x['evidence']['graph_proof']['projection'].pop('handoff')
 assert x==y
print('SM70_SAME_WORK_DIAGNOSTIC_PASS',b['ivf_sha256'])
PY
    test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)"
    exit 0
fi
[[ $# == 0 ]]
export CUDA_VISIBLE_DEVICES=
grep -E '^pswp(in|out) ' /proc/vmstat >panel-swap-before
for rep in 1 2 3; do
    if (( rep % 2 )); then order=(cold reuse); else order=(reuse cold); fi
    for mode in "${order[@]}"; do
        out="rep-$rep-$mode"; extra=(); [[ $mode != reuse ]] || extra=(--rd-reuse)
        echo "D01_PANEL_START $out"
        python3 -u continuous_cpu.py "${args[@]}" --route graph-cpu "${extra[@]}" --out "$out" >"$out.log" 2>&1
        cmp "$BASE/selected.ivf" "$out/selected.ivf"
    done
done
python3 -B - "$BASE" <<'PY'
import json,pathlib,sys,statistics
base=json.loads((pathlib.Path(sys.argv[1])/'report.json').read_text());pairs=[]
for rep in (1,2,3):
 a,b=[json.loads(pathlib.Path(f'rep-{rep}-{m}','report.json').read_text()) for m in ('cold','reuse')]
 for r in (a,b):
  for k in ('ivf_sha256','recon_sha256','ledger_sha256','keys','frames','dual_decoder_exact'):assert r[k]==base[k],k
 t=b['context']['rd_reuse_report'];assert t['regions']==4800 and t['hits']>0 and t['logical_calls']==t['hits']+t['physical_calls']
 c=a['context']['encode_timing']['wall_ns'];h=b['context']['encode_timing']['wall_ns'];pairs.append(dict(rep=rep,cold_ns=c,reuse_ns=h,ratio=c/h))
r=dict(status='SCOPED_CPU_DIAGNOSTIC',pairs=pairs,median_ratio=statistics.median(p['ratio'] for p in pairs),formal_authority=False)
with open('panel-report.json','x') as f:json.dump(r,f,indent=2)
print('D01_PANEL_PASS',json.dumps(r))
PY
grep -E '^pswp(in|out) ' /proc/vmstat >panel-swap-after
C="/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)"
cat "$C/memory.peak" "$C/memory.swap.current" >panel-memory-terminal

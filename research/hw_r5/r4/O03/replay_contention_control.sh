#!/usr/bin/env bash
set -euo pipefail
test "$(hostname -s)" = cc
M=/home/cc/build/hw-r5-m61-stream.bRHRae
D=/home/cc/build/hw-r5-m68b-contention.4DUtbC
E=/home/cc/build/hw-r5-m67-engine-trace.t8Bp1C
C=/home/cc/build/hw-r4-e02.pevGAw/resident.cubin
L=/home/cc/build/hw-r4-e02.pevGAw/pinned-native.so
P="$E/repo/research/hw_r5/tasks/S05/hpm"
B="$D/build/modules/scheduler/execution/hetero_contention_real"
Q="$E/build/modules/scheduler/execution/hetero_lifetime_cross_frame_real"
exec 8>/home/cc/.cache/v100-shared-lease/lease.lock
flock -n 8 || { echo SHARED_LEASE_BUSY; exit 77; }
exec 9>/home/cc/build/gpu-av1-physical.lock
flock -n 9 || { echo PROJECT_LEASE_BUSY; exit 77; }
idle(){ [[ $(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits | tr -d ' ') == 0,0 ]] && [[ -z $(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits) ]]; }
wait_idle(){ local i; for i in $(seq 1 15); do if idle; then return 0; fi; sleep 1; done; return 77; }
wait_idle
O=$(mktemp -d /home/cc/build/hw-r5-r4-o03-contend.XXXXXX)
echo "EVIDENCE=$O"
verify(){
  (cd "$D"; echo "b726030f9bbc21ea4097047c0981bc7c5339f05b3d83257b1f331032b69967cf  frozen.sha256" | sha256sum -c -; sha256sum -c frozen.sha256) > "$O/contend-$1.verify"
  (cd "$E"; echo "6ec617d18be5e218e86a27d7134397ac7e4056f0cc1ec11e4cf603b9bda18bf9  frozen.sha256" | sha256sum -c -; sha256sum -c frozen.sha256) > "$O/control-$1.verify"
}
verify before
grep -E 'pswpin|pswpout' /proc/vmstat > "$O/swap-before.txt"
nvidia-smi -q > "$O/gpu-before.txt"
lscpu > "$O/cpu-topology.txt"
for t in 420 550; do
  use=calibration; [[ $t == 420 ]] || use=holdout
  for rep in 0 1; do
    arms='C G H D CGHD'
    if (( (rep + (t==550)) % 2 )); then arms='CGHD D H G C'; fi
    for arm in $arms; do
      wait_idle
      tag="$O/$use-$t-$rep-$arm"
      cat /proc/loadavg > "$tag.load"
      timeout 60 "$B" "$C" "$L" "$D/media/$t.yuv" "$M/oracle/$t-cpu-recreate-" 8 "$arm" 4 24 physical 32 interleave > "$tag.json" 2>"$tag.stderr"
      python3 - "$tag.json" "$arm" <<'PY'
import json,sys
r=json.load(open(sys.argv[1])); a=sys.argv[2]
assert r['exact'] is True and r['context_destroyed'] is True
assert (r['arm'],r['order'],r['shape'],r['lanes'],r['batch'],r['pairs'],r['smt'])==(a,'interleave',32,4,24,8,False)
assert r['cpu_groups']==(2048 if 'C' in a else 0) and r['gpu_groups']==(2048 if 'G' in a else 0)
assert r['proofs']==(256 if 'C' in a else 0)+(176 if 'G' in a else 0)+(8 if 'H' in a else 0)+(8 if 'D' in a else 0)
for flag,k in [('H','up'),('D','down')]:
 assert r[k+'_bytes']==(63037440 if flag in a else 0)
 assert r[k+'_event_ns']<=r[k+'_span_ns']+20000
 assert (r[k+'_event_ns']>0)==(flag in a)
assert r['service_ns']>0
PY
      echo "PASS $use $t $rep $arm"
    done
  done
  order='off host'; [[ $t == 420 ]] || order='host off'
  for arm in $order; do
    wait_idle
    tag="$O/$use-$t-control-$arm"
    cat /proc/loadavg > "$tag.load"
    (
      unset HPM_TRACE HPM_ENGINE HPM_SERIAL
      export HPM_FIXED=1 PYTHONDONTWRITEBYTECODE=1
      if [[ $arm == host ]]; then export HPM_TRACE=1; fi
      timeout 120 "$Q" "$C" "$L" "$E/media/$t.yuv" "$M/oracle/$t-cpu-recreate-" 128 bound "$tag" roomy "$E/calibration.tsv"
    ) > "$tag.json" 2>"$tag.stderr"
    if [[ $arm == host ]]; then PYTHONDONTWRITEBYTECODE=1 python3 "$P/analyze.py" "$tag.hpm.csv" "$tag.json" > "$tag.hpm.json"; fi
    python3 - "$tag.json" "$arm" <<'PY'
import json,sys
r=json.load(open(sys.argv[1])); a=sys.argv[2]
assert r['exact'] is True and r['terminal_zero'] is True and r['context_destroyed'] is True
assert r['pairs']==128 and r['proofs']==7295 and r['hpm_dropped']==0 and r['device_events']==0
assert r['service_ns']>0 and r['owner_cpu_ns']>0
keys=('poll_cpu_ns','launch_cpu_ns','consume_cpu_ns','finalize_cpu_ns','source_cpu_ns')
if a=='host':
 assert 0<sum(r[k] for k in keys)<=r['owner_cpu_ns'] and r['hpm_events']>0 and r['hpm_capacity_bytes']==5242880
else:
 assert r['hpm_events']==0 and all(r[k]==0 for k in keys)
PY
    echo "PASS $use $t control $arm"
  done
done
wait_idle
grep -E 'pswpin|pswpout' /proc/vmstat > "$O/swap-after.txt"
diff "$O/swap-before.txt" "$O/swap-after.txt"
nvidia-smi -q > "$O/gpu-after.txt"
verify after
(cd "$O"; sha256sum *-*.json *.load *.stderr *.verify swap-*.txt > replay.sha256; sha256sum -c replay.sha256 > replay.verify)
echo 'REFERENCE_CONTROL_CONTENTION_REPLAY_COMPLETE'

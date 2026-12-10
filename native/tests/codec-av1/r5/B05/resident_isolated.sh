#!/usr/bin/env bash
# B05 isolated resource successor: exact same resident candidate workload.
set -euo pipefail
test "$(hostname -s)" = cc
D="$(pwd)"
test "$#" = 1
out="$1"
test ! -e "$out"
mkdir "$out"
C="/sys/fs/cgroup$(awk -F: '$1=="0"{print $3}' /proc/self/cgroup)"
test "$(cat "$C/memory.max")" = 12884901888
test "$(cat "$C/cpu.max")" = "100000 100000"
test "$(cat "$C/memory.swap.max")" = 0
test "$(cat "$C/pids.max")" = 128
test "$(taskset -pc $$ | awk '{print $NF}')" = 0
test "$(cat "$C/memory.swap.current")" = 0
cat "$C/memory.events" >"$out/memory-before.txt"
cat "$C/memory.pressure" >"$out/pressure-before.txt"
grep -E '^pswp(in|out) ' /proc/vmstat >"$out/swap-before.txt"
grep -E 'MemAvailable|SwapFree' /proc/meminfo >"$out/host-before.txt"
K="$D/resident-projection.cubin"
echo 'fab940b722292dc305efe9e8effebca166443f9b78f8dd89986cba3978ec6617  resident-projection.cubin' | sha256sum -c
echo 'd0b77ceb44bebfb9e0e678278681fd25593dc67af370be34cb79cceae738ae2b  graph-build/libr5_resident_projection.so' | sha256sum -c
export PYTHONPATH="$D/native/modules/codec-av1/physical/rd:$D/native/modules/codec-av1/algorithms/mode:$D/native/tests/codec-av1/r5/B04" PYTHONDONTWRITEBYTECODE=1
B=/home/cc/build/hw-r5-r5/b02-cpu-legal.6ZYflO
G=/home/cc/build/hw-r5-r5/b02-gpu-witness.l8GsJ8/actual
exec 8>/home/cc/.cache/v100-shared-lease/lease.lock
flock -n 8 || exit 77
exec 9>/home/cc/build/gpu-av1-physical.lock
flock -n 9 || exit 77
test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)" || exit 77
args=(--repo "$D" --native "$D/b05-mode.so" --bridge "$D/b04-build/libr5_proposal_bridge.so" --graph "$D/graph-build/libr5_region_graph.so" --frame-handoff "$D/graph-build/libr5_frame_handoff.so" --resident-provider "$D/graph-build/libr5_resident_projection.so" --cubin "$K")
for k in historical translation; do
 timeout 180 python3 -u native/tests/codec-av1/r5/B05/composed_stream_real.py "${args[@]}" --input "$B/$k.yuv" --shortlist "$G/$k.short" --out "$D/$out/$k" | tee "$out/$k.log"
 cmp "$out/$k/k4.ivf" "resident-cpu-fixed-$k/k4.ivf"
 cmp "$out/$k/k4-replay.ivf" "resident-cpu-fixed-$k/k4-replay.ivf"
 python3 - "$out" "$k" <<'PY'
import json,sys
from pathlib import Path
d,k=sys.argv[1:];a=json.loads(Path(f"resident-cpu-fixed-{k}/report.json").read_text());b=json.loads(Path(f"{d}/{k}/report.json").read_text())
assert a.pop("backend")=="cpu_projection" and b.pop("backend")=="sm70_resident"
assert a.pop("frame_handoff") is None and b.pop("frame_handoff")["context_destroyed"]==1
for x,y in zip(a["runs"],b["runs"]):
 assert x.pop("device") is None
 z=y.pop("device")
 assert z["closed"]==1 and z["waves"]==300 and z["items"]==y["ready"] and z["h2d"]==737280+40*z["items"]
 print("LOCAL_PAIRED",k,x["tag"],x["provider_wall_ns"]/y["provider_wall_ns"])
 x.pop("provider_wall_ns");y.pop("provider_wall_ns")
assert a==b
print("EXACT",k)
PY
done
timeout 60 python3 -u native/tests/codec-av1/r5/B05/composed_stream_real.py "${args[@]}" --input "$B/historical.yuv" --shortlist "$G/historical.short" --out "$D/$out/fault" --inject-rd | tee "$out/fault.log"
test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)"
nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tee "$out/gpu-terminal.txt"
flock -u 9; flock -u 8
grep -E '^pswp(in|out) ' /proc/vmstat >"$out/swap-after.txt"
grep -E 'MemAvailable|SwapFree' /proc/meminfo >"$out/host-after.txt"
cat "$C/memory.events" >"$out/memory-after.txt"
cat "$C/memory.pressure" >"$out/pressure-after.txt"
cat "$C/memory.peak" >"$out/memory-peak.txt"
cat "$C/memory.swap.current" >"$out/swap-current.txt"
python3 - "$out" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])
def counters(n):return dict((k,int(v)) for k,v in map(str.split,(p/n).read_text().splitlines()))
a,b=counters("memory-before.txt"),counters("memory-after.txt")
s,t=counters("swap-before.txt"),counters("swap-after.txt")
delta={k:b[k]-a[k] for k in a}
swap={k:t[k]-s[k] for k in s}
peak=int((p/"memory-peak.txt").read_text());current=int((p/"swap-current.txt").read_text())
def full(n):
 return int(next(x for x in (p/n).read_text().splitlines() if x.startswith("full ")).split("total=")[1])
full_delta=full("pressure-after.txt")-full("pressure-before.txt")
ok=all(v==0 for v in delta.values()) and peak<=2147483648 and current==0 and full_delta==0 and all(v==0 for v in swap.values())
r=dict(status="PASS" if ok else "HOLD_RESOURCE",memory_peak=peak,memory_events_delta=delta,swap_current=current,global_swap_delta=swap,cgroup_full_pressure_us=full_delta,limits=dict(memory_max=12884901888,observed_peak_max=2147483648,swap_max=0,tasks_max=128,cpus=[0],cpu_quota="100000 100000"))
(p/"resource-receipt.json").write_text(json.dumps(r,sort_keys=True,indent=2)+"\n")
print(json.dumps(r))
assert ok,"strict isolated resource gate"
PY
sha256sum "$out"/{historical,translation}/report.json "$out/fault/fault.json" "$out/resource-receipt.json"
echo B05_ISOLATED_RESIDENT_PASS

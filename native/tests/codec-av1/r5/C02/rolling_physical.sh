#!/usr/bin/env bash
# Actual fixed C02 physical composition, one bounded isolated successor.
set -euo pipefail
test "$(hostname -s)" = cc
D="$(pwd)"
C="/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)"
test "$(cat "$C/memory.max")" = 12884901888
test "$(cat "$C/memory.swap.max")" = 0
test "$(cat "$C/cpu.max")" = "100000 100000"
test "$(cat "$C/pids.max")" = 128
test "$(taskset -pc $$ | awk '{print $NF}')" = 0
A=/home/cc/build/hw-r5-r5/b05-original.3pculy
F=/home/cc/build/hw-r5-r5/b06-actual.kg0JqG/filter-sm70.cubin
cat <<PINS | sha256sum -c
3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe  legacy-long/native.so
50693eed07b57ac7587d21f32585dc98d84f483c34d35c868598830ec8a8e2f3  fixed18.yuv
62bb2afcd730b2c08a9f59af8a7f6c4de5534bb04d1c2045c22b18f4b2002968  control/libr5_entropy.so
2f5e1c69a61ad2f8cdb55277045365cb5ce9d4c6f692139183fc6eaf3cc12be4  $A/b05-mode.so
2dabddc89b07ffb7b1eeff4627c7db5c1a415b23178b8b38287ca8eb19562dd3  $A/b04-build/libr5_proposal_bridge.so
2f335c9b80200b2f93e846ce2eafc41cd345890aca2318180f8f6499de4bb957  $A/graph-build/libr5_region_graph.so
4273c8be19c375ae26b8a4764dd34e2382ae0d46f3d19136c40dd37e28fbcd2b  $A/graph-build/libr5_frame_handoff.so
d0b77ceb44bebfb9e0e678278681fd25593dc67af370be34cb79cceae738ae2b  $A/graph-build/libr5_resident_projection.so
fab940b722292dc305efe9e8effebca166443f9b78f8dd89986cba3978ec6617  $A/resident-projection.cubin
2705518ea08d4e6ceb14a5619313faae84df23867dd61b6331d2047a0522be49  $F
e8ae624284483fa838f13074a2b56af348d4c98ec83311c4e21fee6baf4cbbf7  integrated-cpu/report.json
PINS
exec 8>/home/cc/.cache/v100-shared-lease/lease.lock
flock -n 8 || { echo SHARED_LEASE_BUSY; exit 77; }
exec 9>/home/cc/build/gpu-av1-physical.lock
flock -n 9 || exit 77
test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)" || exit 77
mkdir integrated-physical
O="$D/integrated-physical"
cat "$C/memory.events" >"$O/memory-before"
cat "$C/memory.pressure" >"$O/pressure-before"
grep -E '^pswp(in|out) ' /proc/vmstat >"$O/swap-before"
export PYTHONPATH="$D/native/modules/codec-av1/semantic/long_gop:$D/native/modules/codec-av1/physical/rd:$D/native/modules/codec-av1/algorithms/mode:$D/native/modules/codec-av1/algorithms/filter:$D/native/tests/codec-av1/r5/B04:$D/native/tests/codec-av1/r5/C01:$D/research/g06f/f02:$D/research/g06i" PYTHONDONTWRITEBYTECODE=1
args=(--repo "$D" --input "$D/fixed18.yuv" --build "$D/legacy-long" --control "$D/control" --assets "$A" --filter-cubin "$F" --frames 18 --route sm70)
timeout 300 python3 -u native/tests/codec-av1/r5/C02/rolling_integrated_real.py "${args[@]}" --out "$O/long" | tee "$O/long.log"
cmp "$O/long/selected.ivf" integrated-cpu/selected.ivf
python3 - "$O" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])
a=json.loads(Path("integrated-cpu/report.json").read_text());b=json.loads((p/"long/report.json").read_text())
assert a.pop("route")=="cpu" and b.pop("route")=="sm70"
for x,y in zip(a["frames"],b["frames"]):
 assert x.pop("filter_device") is None
 z=y.pop("filter_device");assert z["context_destroyed"] and z["ac"]==0
 if not x["key"]:
  assert x["projection"].pop("device") is None and x["projection"].pop("handoff") is None
  z=y["projection"].pop("device");h=y["projection"].pop("handoff")
  assert z["closed"]==1 and z["waves"]==300 and z["h2d"]==737280+40*z["items"] and h["context_destroyed"]==1
assert a==b
print("C02_EXACT_ALL_FRAMES_AND_FINALISTS")
PY
timeout 90 python3 -u native/tests/codec-av1/r5/C02/rolling_integrated_real.py "${args[@]}" --out "$O/fault" --inject 3 | tee "$O/fault.log"
test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)"
nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tee "$O/gpu-terminal"
flock -u 9; flock -u 8
cat "$C/memory.events" >"$O/memory-after"
cat "$C/memory.pressure" >"$O/pressure-after"
grep -E '^pswp(in|out) ' /proc/vmstat >"$O/swap-after"
cat "$C/memory.peak" >"$O/peak"
cat "$C/memory.swap.current" >"$O/swap-current"
python3 - "$O" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])
def counts(n):return {k:int(v) for k,v in map(str.split,(p/n).read_text().splitlines())}
def delta(a,b):return {k:counts(b)[k]-v for k,v in counts(a).items()}
m=delta("memory-before","memory-after");s=delta("swap-before","swap-after")
def full(n):return int(next(x for x in (p/n).read_text().splitlines() if x.startswith("full ")).split("total=")[1])
peak=int((p/"peak").read_text());swap=int((p/"swap-current").read_text());pressure=full("pressure-after")-full("pressure-before")
ok=peak<=2*1024**3 and not any(m.values()) and not any(s.values()) and swap==pressure==0
r=dict(status="PASS" if ok else "HOLD_RESOURCE",peak=peak,swap_current=swap,global_swap_delta=s,memory_events_delta=m,full_pressure_us=pressure)
(p/"resource.json").write_text(json.dumps(r,sort_keys=True,indent=2)+"\n");print(json.dumps(r));assert ok
PY
sha256sum "$O/long/report.json" "$O/fault/fault.json" "$O/resource.json"

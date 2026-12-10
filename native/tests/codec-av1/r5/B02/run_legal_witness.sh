#!/usr/bin/env bash
# Bounded B02 witness on the original physical host. No concurrent exception active.
set -euo pipefail
[[ $# == 2 && ( "$1" == --cpu-replay || "$1" == --exclusive-gpu ) ]] || { echo "usage: --cpu-replay|--exclusive-gpu NEW_OUTPUT_DIR" >&2; exit 2; }
mode=$1
R=$(realpath -m "$2")
test "$(hostname -s)" = cc
B=/home/cc/build/hw-r5-r5/b02-cpu-legal.6ZYflO
REF=/home/cc/build/hw-r5-r5/c01-packet.VSgk3F/reference
cd "$B"
test "$(git rev-parse "$(git write-tree):native")" = 17925d84a6b1eae5f3034c8b4dc78e90315d0e82
sha256sum -c <<'PINS'
0f7dc6c48c6d24918e0edf002cb862af574b7521f3a17af1872d1e9bb8f8e141  build/r5_motion_export_real
600dbb374d441513518689d1495b1dc8e617a2fd20d7c3d09bfa31b652e18194  build/r5_motion_oracle_export
911564fd1f87d5ea592aed1230768173cf9bba4f31c5384d3eaa0aa5d105ecd4  native/tests/codec-av1/r5/B02/motion_syntax_real.py
f997f9defb05604d5a01fd3a63b5190798c8389bf9d8897bbfe0045ee6e745b7  historical.yuv
78e9ed3abfb3b83e1792fd94a4f08514d2c8bf9e1d573bc17ba5c79c5c545272  translation.yuv
ab524c44baadfe34e4ac5c956e55a87f02d4e04922392ac98cf8db201d50a753  historical.gray
1fe9deb25d74789dc1e1f23c2c8621bb5624405cc29db67f617f6f36bc30f75d  translation.gray
e6fff0c3a7828a41e1ad54fd026614d5ccdfc17175ea23bdd6918a8af776046e  historical.short
5702be39b3d2f3f767aaa0b5cca7ac6adc8b599135c93955fd826bda21960eb5  translation.short
7000e358c3b986dd6518bb0c9c2a2c740e176490328a8d8f7d66da290672e712  historical/report.json
bcf97f69f9bb5be89f2465714c03651aedef1e7197a24b7fcef04de4faeb05a4  translation/report.json
PINS
mkdir "$R"
if [[ "$mode" == --exclusive-gpu ]]; then
    (
        exec 8>/home/cc/.cache/v100-shared-lease/lease.lock
        flock -n 8 || { echo SHARED_LEASE_BUSY; exit 77; }
        exec 9>/home/cc/build/gpu-av1-physical.lock
        flock -n 9 || exit 77
        test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)" || exit 77
        timeout 35 ./build/r5_motion_export_real historical.gray "$R/historical.short" translation.gray "$R/translation.short" | tee "$R/export.log"
        grep -Fx 'B02_OPEN_PASS pairs=2 blocks=1920' "$R/export.log"
        test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)"
        nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader | tee "$R/gpu-terminal.csv"
    )
    route=gpu-open
else
    for k in historical translation; do
        timeout 30 taskset -c 0 ./build/r5_motion_oracle_export "$k.gray" "$R/$k.short" | tee "$R/$k-export.log"
    done
    route=cpu-oracle
fi
# GPU lease is released before syntax or decoder work. Never label CPU output GPU.
export PYTHONDONTWRITEBYTECODE=1
for k in historical translation; do
    cmp "$k.short" "$R/$k.short"
    timeout 90 taskset -c 0 python3 -u native/tests/codec-av1/r5/B02/motion_syntax_real.py --repo "$REF" --input "$B/$k.yuv" --shortlist "$R/$k.short" --out "$R/$k" --proposal-route "$route" | tee "$R/$k.log"
done
python3 - "$B" "$R" "$route" <<'PY'
import json,sys,hashlib
from pathlib import Path
b,r=map(Path,sys.argv[1:3]);route=sys.argv[3]
for k in ("historical","translation"):
    old=json.loads((b/k/"report.json").read_text())
    new=json.loads((r/k/"report.json").read_text())
    assert [x["route"] for x in new["routes"]]==["native-cpu",route]
    old["routes"][1]["route"]=route
    assert new==old, "syntax/reference/bitstream drift"
    for x in new["routes"]:
        assert hashlib.sha256((r/k/(x["route"]+".ivf")).read_bytes()).hexdigest()==x["ivf_sha256"]
print("B02_LEGAL_WITNESS_PASS",route,"pairs=2")
PY
sha256sum "$R/"*.short "$R/"*/report.json "$R/"*/*.ivf

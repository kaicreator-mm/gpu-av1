#!/usr/bin/env bash
# B00 successor controller; run on cc, never on relay. No favorable retry.
set -euo pipefail
umask 077
[[ $(hostname -s) == cc && $(id -un) == cc ]] || { echo 'HOLD: wrong host'; exit 1; }
D=/home/cc/build/hw-r5-r5/b00-swapin-policy-8f6a98b
O=/home/cc/build/hw-r5-r5/b00-recovery-stage.Mbg0Kl/successor
P=/home/cc/build/hw-r5-r5/b00-source.jT7wfr/tools.json
cd "$D"
exec 9>"$D/batch-controller.lock"
flock -n 9 || { echo 'HOLD: controller busy'; exit 1; }
while read -r expected file; do
    [[ $(git hash-object -- "$file") == "$expected" ]] || { echo "HOLD: source drift: $file"; exit 1; }
done <<'BLOBS'
e5717fb55903feda0b62fb5270128e6b2ae054a4 formal_matrix_runner.py
b3139bbe1179f90a24a222cb3898d56ab47c5568 resource_policy.py
515993a9993849255fd8b19a76d8eab84a6d5e99 benchmark_core.py
a22232d4e7a0416ea34e5987d2e59e68744ec87d source_admission.py
9e8f5e59b6854fee1b94ce13a1c2b7f10bb975d2 ivf_audit.py
dabc19e3eba822299f1c6ed9167edcfb61570b2c gop_audit.py
3b08e34437ca260ac8d5ac5b046d9a7b1e0d4b29 comparator_matrix.py
37b94fb587d5d7d47fe5f1e1a1c4c8d0a3022c9c protocol-draft.json
de38bfb1c1855fbdb2af82aad84d963f4aef9bae tuning-manifest.json
fa4641334896be680edfe0709a375eb26dac5bd6 readiness_packet.py
abdc964e40298dcdf3015f9570b63a18da2b21be holdout_gate.py
47ce952db73c85349b50335b59175fb93c2b3144 host_resource_gate.py
BLOBS
printf '%s  %s\n' e04a74f77526b4f6eaa64bc53e41b8ce68430601255fc35d45539aac86fc42c2 "$P" | sha256sum -c -
count() {
    /usr/bin/python3 -B - "$O" <<'PY'
import json,sys
from pathlib import Path
from formal_matrix_runner import exact_plan,verified_prefix
m=exact_plan(json.loads(Path('protocol-draft.json').read_text()),json.loads(Path('tuning-manifest.json').read_text()))
print(len(verified_prefix(Path(sys.argv[1]),m)))
PY
}
n=$(count)
[[ "$n" =~ ^[0-9]+$ ]] && (( n >= 24 && n <= 144 && n % 4 == 0 )) || { echo 'HOLD: invalid prefix'; exit 1; }
if [[ ${1-} == --preflight ]]; then
    echo "B00_PREFIX=$n/144; no execution authorized by preflight"
    exit 0
fi
[[ $# == 0 ]] || { echo 'HOLD: unexpected argument'; exit 1; }
while (( n < 144 )); do
    [[ -z $(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits) ]] || { echo 'HOLD: GPU busy'; exit 77; }
    echo "B00_GROUP_START $n/144"
    # The exact Python runner rechecks shared/project admission and GPU idle.
    # Journal retains workload output even if the SSH client disconnects.
    systemd-run --user --wait --collect \
        -p MemoryAccounting=yes -p MemoryMax=48G -p MemorySwapMax=0 \
        -p TasksMax=1024 -p CPUAffinity=0-15 -p RuntimeMaxSec=900 \
        /usr/bin/python3 "$D/formal_matrix_runner.py" --protocol "$D/protocol-draft.json" \
        --tuning "$D/tuning-manifest.json" --pins "$P" --out "$O"
    next=$(count)
    (( next == n + 4 )) || { echo 'HOLD: unexpected prefix'; exit 1; }
    n=$next
    echo "B00_VERIFIED_PREFIX=$n/144"
done
[[ -s "$O/matrix-summary.json" ]] || { echo 'HOLD: missing summary'; exit 1; }
sha256sum "$O/matrix-summary.json"
echo 'B00_MATRIX_COMPLETE_ONLY; full clip, curve eligibility, independent acceptance remain'

#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# Dedicated transient service, includes parent and every child. RuntimeMaxSec
# includes compile time too, deliberately more conservative than the group cap.
entry=("$HERE/run_session.py" --execute)
if [[ "${1:-}" == "--integration" ]]; then
  shift
  entry=("$HERE/../integration/run_comparison.py")
fi
exec systemd-run --user --wait --pipe --collect \
  --property=MemoryMax=2147483648 --property=MemorySwapMax=0 \
  --property=RuntimeMaxSec=120s --property=KillMode=control-group \
  --property=TimeoutStopSec=1s --setenv="LD_LIBRARY_PATH=$(printenv LD_LIBRARY_PATH || true)" \
  python3 "${entry[@]}" "$@"

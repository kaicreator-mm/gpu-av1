# O01 slice16 contextual selection across a verification boundary

Scope: extend slice15's real consumer to its existing boundary graph with distinct verifier and publish-only callback. Source commit e13110ef3ecc84f021613e8f3968d92e32c73e60; exact changed consumer blob 5bad158b8b70c13fb4b6993dfe682afdc472790e, tested by strict Release C++20 -Wall -Wextra -Wpedantic -Werror compilation/link against unchanged integrated native tree a698caf61d45c5262b1e96e91c2ea5813e04f567 (slice15 56/56 CTest inherited, not rerun for this test-only edit). Isolated source and executable, no shared source edits. Frozen media manifest SHA256 02dc96b4bdd5ba490758247579cca3c510f2a23fd8529528b08090085d65305c and 420/550 media hashes rechecked.

V100 first run job_01M9C34AYB00AZMW9T9X26Q87M: all four executables exited normally with exact oracle/terminal zero/context destroyed, but outer pairing assertion incorrectly demanded identical CPU/GPU routing. Retain failed job. Correct pairing requires same total semantic work, independent output, commit/proof/transfer counts and bytes, not identical route mix. Rerun job_01M9C36QHA00KDFRCK4YA1TT1X exit0, raw evidence /home/cc/build/hw-r5-r4-o01-integrated.wdHsPg/contextual-boundary-fixed.VWnHMT/analysis.json, first evidence contextual-boundary.EUe9Fd. Binary and frozen inputs verified before/after; shared/project lease, GPU idle before/after each, eight-core bounded monitoring, swap unchanged.

| Region | Goal | Window | CPU/GPU computes | Estimated ms | Actual executor wall ms | Device MiB | Host/pinned MiB |
|---|---|---:|---|---:|---:|---:|---:|
| 420 | estimated latency | 24 | 28/32 | 3.21 | 53.743869 | 14 | 10 |
| 420 | device residence | 12 | 24/36 | 6.74 | 41.582541 | 10.5 | 7.5 |
| 550 | estimated latency | 24 | 28/32 | 3.21 | 52.420760 | 14 | 10 |
| 550 | device residence | 12 | 24/36 | 6.74 | 40.005679 | 10.5 | 7.5 |

Each run 60 computes, 12 commits, 24 transfers, 96 proofs, 84 retirements, H2D/D2H 6 MiB each. Pair digest 420=6778296557550628301; 550=15550223837465794294. Four correct rerun executions, 384 proofs, 336 retirements. Peak sampled GPU 325 MiB; RSS < 127 MB; four threads. Observed latency-goal is slower by about 29.2% and 31.0% respectively; synthetic scoped prices not qualified, descriptive paired timings only, no production speedup or statistical generalization. Window and route mix jointly changed; do not attribute difference solely to window. Same objective implementation now consumed in chain and verification-boundary graph. Preserve per-context estimates vs measured discrepancy and actual route composition in future O04; no universal winner. Independent early-reader and standalone wake/prefetch remain unqualified; no default policy promotion, DAG completion or O04 admission.

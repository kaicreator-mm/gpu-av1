# HW-R4 B01 — paired native host diagnostic

Base: Slice03 exact code 219fe22ee2c4b2dc2c143888d8206c27e7c49f0e.
This independent B01 implementation lane does not edit the native I/P
controller, active DAG, or other workspace's motion/Session work. It
adds a real codec measurement runner, not a new review gate.

## Executable contract

Use paired_native.py with explicit executable/input SHA256, the pinned
algorithm binary, a Slice03 exact reference report, fresh output
directory, and one admitted logical CPU. ABBA (serial, continuous,
continuous, serial) per round. No timing result is accepted if any
canonical ledger, proposals, tile, IVF, visible reconstruction, or
actual numeric work count differs. Serial and continuous runtime
accounting is checked separately. Record process wall time, codec
internal wall time, child user/system time and host load; compare both
adjacent pairing directions and report per-arm median/range. The
reference decoder evidence is inherited only for byte-identical
outputs; this runner does not invoke fresh decoders. Outputs are
diagnostics (full ledgers enabled), not ordinary Session timing.
No physical CPU scaling, correlated activity, memory residency,
GPU/DMA counters or Q01 qualification from this harness.

## Actual host observations

Release fresh build from exact Slice03, 7/7 CTest, 6/6 harness tests.
One logical CPU, aliyun-sg temporary build host, concurrent unrelated
jobs; no isolated host performance qualification. 640x384 two ABBA
rounds (8 encodes), 1920x1080 one ABBA round (4 encodes), all five
output hashes and numeric work counts exact to qualified Slice03.

| Geometry | Serial median s | Continuous median s | Adjacent paired speed ratios (serial/continuous) |
|---|---:|---:|---|
| 640x384 | 1.559739092 | 1.5140595065 | 0.906678, 1.084876, 1.020144, 0.983349 |
| 1920x1080 | 12.959818201 | 12.803031448 | 1.048985, 0.976360 |

The ratios straddle 1.0 in both workloads. Small-arm range/median
32.4–40.4%; HD 2.35–4.82%, only two observations per arm. Do not
claim a meaningful speedup, freeze thresholds, or compare with
different strategy/scope native motion or R3 physical GPU times.
Full per-run observations in results/b01-paired-host/{small,hd}.json.
An initial preflight rejected a missing temporary native.so before
any encode; recovered from a SHA256-identical existing copy and
reran with the unchanged pin. Temporary build artifacts not evidence
storage; commit reports and executable protocol.

## Method B01-M01 — paired measurement must preserve actual work

A speed claim is invalid when a backend silently changes candidate
work, drops output, or compares unlike diagnostic modes. Bind
exact artifacts and numeric counts first, pair both time directions,
retain each observation and disclose noise. Keep CPU-only serial
and continuous controls even when native GPU is integrated; compare
identical strategy and workload. A single-logical-CPU scheduling
experiment is not a high-performance heterogeneous pipeline. B01
still needs prospective numerical gates with owner confirmation,
real representative four/six-frame native strategy, same-host
physical CPU/serialized GPU/mixed comparisons and correlated task,
CPU, GPU and DMA intervals/actual per-object transfer and resource
accounting. Focus implementation on N03/S01/D01 and native providers;
do not spend time retuning a local queue on this noisy host.

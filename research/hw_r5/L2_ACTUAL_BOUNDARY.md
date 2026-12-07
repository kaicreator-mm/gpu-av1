# HW-R5 L2 actual codec placement witness — M02

Frozen Product version/hw-r5@1a255d961d2b8d8aa88c2733ff064e6cebe91ac8,
research Issue #35. Tested research source 4f0025eedb5d58d61ce54a363a06890f32368351
tree 64fd6dffbae227a9e4200ddfe0f897a732404a40, based on exact combined R4
preflight. Evidence E3 for a **scoped** actual physical codec boundary.

H1 scoped PASS: the native fixed GLOBALMV I/P controller can dispatch
actual sparse AC numeric candidates to a real CUDA Provider without
changing ordered contextual RD/entropy decisions. CPU anchor and
remaining numeric candidates execute on CPU. A research-only explicit
owner-thread adapter uses Continuous external events, consumes real
GPU reconstruction/SSE, then unchanged codec candidate filtering,
contextual selection and output. No duplicate CPU inverse on the
GPU-selected work. CUDA arithmetic rejection is handled before pixel
length; provider validates error identity. No change to public C ABI.
The adapter deliberately waits per submitted group; it is not the
production elastic planner.

Actual V100 with exclusive cooperative lease and idle/no compute apps:
640x384 32 groups/42 candidates, 1080p 32 groups/43 candidates.
Actual H2D/D2H 52,256/36,600 and 139,888/78,340 bytes respectively.
Per session provider allocated 1,060,864 bytes device and same pinned,
4,227,584 conservative scratch; clean context destruction.
Both real encodes: five output artifacts identical to same-binary CPU
serial and prior exact independent reference. Fresh libdav1d and
libaom-av1 via FFmpeg each produce byte-identical reconstruction.
Post-run 0 MiB/0% GPU and no compute apps. Receipt includes timings and
process RSS; no performance comparison or milestone promotion because
the experiment is intentionally serialized and scoped.

H2 not qualified for full codec: prior D02 actual rolling score and
selected gather proves scoped numeric retained-slot behavior only.
Here actual codec consumes all GPU reconstructions and does not retain
them through RD selection on device. Actual retained candidates,
reserved progress credits, codec RD-selected gather, filtered reference
version publication and subsequent-frame consumption remain open.
No fake result or repeated numeric-only test is an equivalent witness.
No fresh failure injection, full motion Session or runtime scaling.

Method: validate placement at the actual semantic consumer boundary
before optimizing scheduling. Change only provider selection; compare
all proposals, decisions, syntax and output, not only kernel SSE.
Keep the same executable for CPU/mixed, physical admission and
teardown, independent decoder outputs and exact archived source pins.
Separate architectural viability from throughput and residency claims.
Reuse this witness at L2; do not merge isolated research source into
production without normal Task ownership/validation.

U1 actual fixed GLOBALMV seam supported; motion/full Session remains
an implementation/qualification question with scope explicit.
U2 requires targeted retained-result and real reference lifecycle
evidence/disposition before L2 Freeze. U3 full-codec performance tuning
remains B01/Q01/Q02. This is partial L2 evidence, not L2 or DAG Freeze.

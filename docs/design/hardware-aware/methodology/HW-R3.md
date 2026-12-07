# HW-R3 reusable engineering methods

This is an evidence-driven living record, separate from the task queue.
Use only applicable methods; do not turn them into redundant review gates.

## M01 — Separate numerical readiness from causal commitment
Evidence: HW-R3 slices 01–03. Map immutable source/reference inputs,
fixed prediction and numerical candidate preparation separately from
contextual rate, RD shape selection and ordered commit. First observe
actual execution, then reverse previously admitted requests, then derive
eligible requests online from present inputs. Confirm actual consumption
and exact final decisions/pixels; do not conflate captured replay with
online admission, or online admission with asynchronous execution.
Avoid speculative shape expansion until the dependency is satisfied.
Slice03 shows 14/14 online root/coarse requests consumed in each of a full
resized encode and native two-SB prefix; 120 deferred refinements in the
resized P frame remain causal. Scope each claim.

## M02 — Data ownership before parallel execution
Evidence: slices 02–03. Distinguish immutable numerical identity from
consumer/trial/location/ordinal identity. Admit consumers explicitly,
publish once, acquire only ready data, release after final consumer,
reject stale generation handles and enforce bounded capacity.
Exclude consumer metadata from shared numeric storage or rebind it.
A diagnostic serialized-payload cap is not a physical memory claim.
Production runtime must qualify actual concurrent event and buffer
lifetimes; do not use a single-thread model as proof.

## M03 — Migrate data contracts before migrating control
Evidence: slice 03 P01 initial ABI. Retain reference implementation;
start with small native typed boundaries that actually execute.
Canonical scan-prefix pack/unpack and visible-to-padded frame ownership
must match the original reference byte for byte. Use a real C client
plus differential tests, not a header-only mock or a stub encoder.
Record the bounded search scope and separate ABI, encoder and runtime
qualification. Do not enlarge coefficient coverage only to claim
generality.

## M04 — Separate performance measures and their provenance
Evidence: slices 01–02. Freeze strategy/input/build and collect repeated
uninstrumented baselines, then collect separate calibrated activity
traces. Interval unions/intersections and task consumer attribution
distinguish useful CPU/GPU overlap from submission or discarded work.
Track actual bytes by direction/object, distinguish logical payload
capacity from allocated memory, and never infer SM occupancy from
launch counts. Freeze thresholds before candidate timing. Unknown
physical measurements remain unknown; fixture accounting is not a
device activity producer.

## M05 — Fail closed, recover exact inputs, parallelize available work
Evidence: slices 01–03. Reject failed input digest, recover from
durable pinned data or actual archived output and verify complete
digest before extracting reference. Check shared GPU idle immediately
before any experiment. SSH timeout is unknown availability, not idle.
When occupied/unreachable, continue independent native CPU
implementation and tests. Jump host is temporary; commit durable
source, methodology and receipts to GitHub. Record actual failures,
limits and remaining gates rather than silently substituting easier
experiments.

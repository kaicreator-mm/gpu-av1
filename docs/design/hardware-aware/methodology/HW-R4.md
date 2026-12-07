# HW-R4 engineering methodology

Reuse [HW-R3 M01–M22](HW-R3.md), and all earlier valid methods.
M22 records the architectural course correction. Future slices append
actual observed failures, measurements, useful implementation lessons
and evidence links here; no duplicated abstract method entries.

## R4 working discipline

- Build a real native executable vertical slice, then integrate the
  global runtime and data registry with the actual codec. A successful
  component test is not an end-to-end product pass.
- Advance the independent native controller, scheduler and residency
  workstreams together; use host models only for host acceptance.
  Preserve the independently runnable Python exact oracle.
- Optimize actual critical-path end-to-end work, not busy time, queue
  capacity, algorithm count or an artificially higher device activity
  fraction. Account for every consumed and discarded task and physical
  transfer. Use prospective thresholds and qualified physical evidence.
- Report barriers, incomplete contracts, resource or measurement
  blockers and unqualified performance without promoting defaults.

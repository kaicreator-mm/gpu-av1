# Implementation
Implement bounded per-session slot/event state machine for independent H2D/compute/D2H and last-reader reuse, initially host-only tests; integrate existing CUDA events later.
Keep active runtime unchanged. Reuse existing codec interfaces rather than another scheduler. research/hw_r5/r7/B03/ isolated implementation and tests; later integration requires shared-path handoff and current tests.

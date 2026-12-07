# gpu-av1

High-performance heterogeneous CPU/GPU AV1 software encoder research. No NVENC AV1 requirement.

Status: HW-R3 architecture and implementation planning. HW-R2 has scoped, actual CPU/CUDA native-1080p research evidence; full heterogeneous pipeline and native FFmpeg product qualification remain open.

## Objective
Build a standard-compatible high-performance heterogeneous parallel pipeline: maximize useful CPU multicore/SIMD and GPU concurrency and end-to-end AV1 throughput while reducing cross-device data exchange and synchronization, within correctness, RD and resource constraints. Initial target portable CPU, AVX2, NVIDIA V100 (sm_70), CUDA 12.x, C++20 host/CMake, Linux. Keep AV1 bitstream syntax and normative decoder math unchanged. Python remains an independent research/reference layer. The [HW-R3 design](docs/design/hardware-aware/DESIGN.md) and [active Task DAG](docs/design/hardware-aware/TASK_DAG.md) govern implementation.

Initial experimental envelope: Main profile, 8-bit 4:2:0, 64x64 superblocks, progressive SDR, low-delay key/inter frames. Add 10-bit, broader tools, random access, 4K and FFmpeg after correctness and quality gates. Unsupported features must be rejected or explicitly negotiated, never silently claim support. Compare matched-quality throughput against pinned SVT-AV1 CPU baselines on the same host; 2x initial research goal, 4–6x aspirational, 10x stretch, none promised.

Architecture: GPU-resident original/reconstructed reference buffers; speculative parallel candidate search; dependency-aware exact commit; CPU entropy/OBU writer; pipelined lookahead and filtered reference publication. CPU reference and independent decoders are correctness oracles, not substitutes for GPU execution.

## Development
Git monorepo; proposed directories: docs/design, core, codec, gpu, runtime, reference, tests, benchmarks, integrations/ffmpeg. Use the active issue DAG, exact commit/tree evidence, implementation/tests/measurement-driven fixes, no fabricated benchmark PASS. No ordinary independent-review gates. See [algorithm design](docs/design/algorithm-v0.1.md) when present.

No license selection is presumed; decide before distributing implementation or importing third-party code. Public references are research inputs, not blanket permission to copy code.

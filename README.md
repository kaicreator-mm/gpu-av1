# gpu-av1

GPU-first AV1 software encoder research. No NVENC AV1 requirement.

Status: DESIGN_DRAFT / no encoder implementation or performance acceptance yet.

## Objective
Build a standard-compatible AV1 encoder whose search and reconstruction hot path is redesigned for SIMT rather than mechanically ported from CPU. Initial target NVIDIA V100 (sm_70), CUDA 12.x, C++20 host/CMake, Linux. CPU owns frame policy, rate control and initial entropy serialization. Keep AV1 bitstream syntax and normative decoder math unchanged.

Initial experimental envelope: Main profile, 8-bit 4:2:0, 64x64 superblocks, progressive SDR, low-delay key/inter frames. Add 10-bit, broader tools, random access, 4K and FFmpeg after correctness and quality gates. Unsupported features must be rejected or explicitly negotiated, never silently claim support. Compare matched-quality throughput against pinned SVT-AV1 CPU baselines on the same host; 2x initial research goal, 4–6x aspirational, 10x stretch, none promised.

Architecture: GPU-resident original/reconstructed reference buffers; speculative parallel candidate search; dependency-aware exact commit; CPU entropy/OBU writer; pipelined lookahead and filtered reference publication. CPU reference and independent decoders are correctness oracles, not substitutes for GPU execution.

## Development
Git monorepo; proposed directories: docs/design, core, codec, gpu, runtime, reference, tests, benchmarks, integrations/ffmpeg. Use issue DAG, exact commit/tree evidence, independent review of algorithm and acceptance contracts before implementation, no fabricated benchmark PASS. See [algorithm design](docs/design/algorithm-v0.1.md) when present.

No license selection is presumed; decide before distributing implementation or importing third-party code. Public references are research inputs, not blanket permission to copy code.

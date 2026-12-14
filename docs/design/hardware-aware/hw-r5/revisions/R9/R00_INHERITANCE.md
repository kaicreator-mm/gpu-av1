# R9-R00 — actual source inheritance and transition baseline

Owner direction: upgrade and advance HW-R5 R9. Scope: SVT_NATIVE_HETEROGENEOUS_PORT, ADS 4.19; R8 engineering remains complete. R9-PRE is inherited research, not a second prerequisite DAG. No formal execution authority.

## Exact source integration

- R8 final delivery head 022fe401e6a3408eb94302c619d6fcc3bdaa19fc, tree adf1b190c05e69a843075fed03467e8df2e060b7, controller #28/7706742372: 12/12 complete scoped engineering; old encoder retained.
- R9-PRE 592e8755052cdab42bf3de45518bbc1e063114a8; all 15 PRE source/evidence files in research/hw_r5/r9/svt-port-demo are already in the R9 branch by ancestry, not copied or regenerated.
- Actual R9 draft head 8f17f65a8298e8635ed9d09f73afb092ede750b6, tree cb82de287e727cbaa40531eba9901f5e044c21e6. Direct GitHub compare against R8: 17 commits ahead, 0 behind, exactly 17 added paths (15 research +2 DAG), no changed/deleted R8 production files. No merge conflict or rewrite. This is actual adoption, not a source-only inventory.

## Consumer mapping

| Asset | Consumer | Disposition/boundary |
|---|---|---|
| R8 INHERITANCE.json, experience/hardware-av1/INDEX.json | all R9 | DIRECT_REUSE recursively; preserve exact prior source, qualification and failures; no historical retest |
| native/src/executor.cpp, gav1 runtime/executor contracts | A01, C01 | DIRECT_REUSE, exact host contract verified below; single-task bridge not a performance strategy |
| scheduler/execution/include/hetero/device_plan.hpp, src/device_plan.cpp, rolling_lifetime.hpp, prepared_binding.hpp, batch_partition.hpp | C01, D01 | ADAPT stable neutral mechanism; no second scheduler; full SVT device planner binding still OPEN |
| R8 F04 ENGINEERING_INTEGRATION_RECEIPT.json, F05 ENGINEERING_HANDOFF.md/CLEAN_BUILD_EVIDENCE.md | C02,C03,Z01 | DIRECT_REUSE failure drain, ordered commit, device ownership and release methods; original native scoped encoding proof not new SVT qualification |
| PRE README.md, bridge.cpp, patch_svt.py | A01 | ADAPT actual original SVT2.3.0 12-frame P10 build/encode and 30 calls, bit-identical CPU hook, dual decode; fresh A01 source integration/build remains OPEN |
| PRE ADVERSARIAL_PROBE_RECEIPT.json, overhead_probe.cpp, run_probe.py | A02,C01,D01 | NEGATIVE_BOUNDARY 12 exact CPU encodes, per-call bridge overhead 2.08x P10/1.67x P8; coefficient optimize_b hotspot; sampled time not critical path |
| PRE batch_kernels.cu, batch_kernels_v2.cu, batch_oracle.py, avx_batch.cpp | B01,B02,B03 | ADAPT v2 packed SAD, row-major tie rule, EOB tail only; exact CPU and physical ME/EOB scope; not full RDOQ |
| PRE physical_batch*.py, PHYSICAL_ME_RESIDENCY_RECEIPT.json, BATCH_ME_RDOQ_RECEIPT.md | A02,B01,C01,D01,E01 | DIRECT_REUSE experimental results and NEGATIVE_BOUNDARY; 8192 frame-resident descriptor roundtrip 1.606408ms vs AVX1 9.204839ms/AVX8 1.498013ms; actual legal live batches and persistent AVX2 pool comparison unresolved |
| #188 formal contract and #187 separate research | F01,Z01 | UNRESOLVED independent original qualification; 54 unspent, no holdout access, no gate lowering, #187 unchanged |

## Current affected host verification

Reconstructed the four exact retrieved Git blobs in isolated local temporary environment and independently computed Git blob SHA1 before compiling:
- native/include/gav1/runtime.hpp aac20f88135670650e8beaf52c9bf41322410b31
- native/include/gav1/executor.hpp 38b732e04970ee5ab7d5aec6c081bd8ce578a2bc
- native/src/executor.cpp 47d8db328b255a83ec741743528bea125dc1d150
- native/tests/executor_contract.cpp a3dc9eb1acaa8893b854669e1af168f7e987a241

4/4 exact blob matches. Actual g++ -std=c++20 -O2 -pthread -Wall -Wextra -Werror build and timeout 10 ./executor_contract terminal rc0. Tests cover dependency/ordered commit, persistent workers, invalid graph, compute and commit fault poison. No code modifications. Reuse prior full SVT source build and full encode proof from PRE because all relevant inputs/paths unchanged; current environment test is the affected R8 integration prerequisite, not a fresh whole SVT build. Do not infer physical GPU qualification from host test.

## Attempts and lessons

- Exact GitHub branch/tree compare and readback successful. No need to recreate old branch or repeat PRE.
- Gateway inspection job_01M9TZQSY100QS865G9EJPMG2C timed_out without output; successor job_01M9TZRPYQ00XHADHW6BSXX65B failed without exit code/output. Remote cache and live V100 status unknown; no GPU dispatch, no remote work assumed complete. Local curl DNS failure to Debian archive; local system library exists but not treated as pinned source build.
- Local exact host contract succeeds independently of remote availability. Keep A01 source acquisition/build reproducible; reuse pinned archive and existing accepted source evidence, distinguish new toolchain validation from historical.
- R00 implementation complete scoped source adoption and affected host prerequisite. A01 is next; actual upstream integration remains open. No independent material reviewer receipt asserted. No formal candidate freeze, holdout access or new performance claims.

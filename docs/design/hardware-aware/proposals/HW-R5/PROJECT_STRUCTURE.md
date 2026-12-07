# HW-R5 candidate Monorepo structure

Keep native/ as the production build root and preserve public include/gav1
C ABI during migration. Proposed new module targets (not current code):

```text
native/
  CMakeLists.txt                  # composition and compatibility build entry
  include/gav1/                   # stable public codec C ABI
  modules/
    contracts/                   # neutral descriptors / DataId / capabilities
    scheduler/                   # resource graph / cost / plan / replanning
    runtime/                     # event executor / residency / pools / leases
    backends/
      cpu/                       # generic worker/SIMD dispatch
      cuda/                      # generic CUDA driver, streams, events, DMA
      io/                        # bounded I/O when actual need warrants
    codec-av1/
      graph/                     # codec producer, dependency/commit adapters
      algorithms/                # exact CPU/CUDA variants and codec payloads
      bitstream/                 # CDF, entropy, rate, packet, context
      data/                      # AV1 frames, coefficients, candidate identities
    integration/                 # Session / native FFmpeg adapter
  tests/                         # neutral contracts + actual codec integration
research/                        # historical receipts, oracle, experiments
docs/                            # design, active DAG, methodology, history
tools/                           # build and diagnostic tools
```

Arrows mean dependent -> dependency:
- scheduler -> contracts; runtime -> contracts; CPU/CUDA/I/O backends -> contracts/runtime provider interface.
- codec-av1 -> contracts, codec-specific data/bitstream/algorithms; algorithm adapters may use backend primitive API.
- integration -> codec-av1, scheduler, runtime, selected backend composition.
- No scheduler or generic runtime -> codec-av1 / gav1_data dependency.
- Planner sees capability descriptors and opaque implementation identity,
  not codec callbacks' algorithm state. Dispatch adapter implements
  payload interpretation. No dependency cycle, no new RPC or serialization.
- Generic runtime knows event/commit-domain/lease mechanics, not normative
  entropy or reference rules. Codec owns conditional expansion and publication.

## Actual current file-to-target migration

| Current file / target | Candidate target | Treatment |
|---|---|---|
| core.hpp / core.cpp | codec-av1/data | TaskId includes SB/TX/MV/Q index and coeff types; NOT generic scheduler |
| data.h / data.cpp, coeff, context | codec-av1/data + bitstream | Keep public ABI and frame padding semantics |
| rate, entropy, packet, key_profile and generated .inc | codec-av1/bitstream | Preserve exact symbols and tables |
| continuous.hpp/.cpp, residency.hpp/.cpp | runtime + neutral contracts | Extract neutral events/IDs; replace fixed reader array and ordered global retirement only where legal |
| executor, runtime.hpp/.cpp | runtime | Reuse validated primitives; retain legacy window API for regression until replaced |
| score.h/.cpp | codec-av1/algorithms + cpu backend | Split AV1 score payload/numerics from worker management; preserve C ABI adapters |
| cuda_provider.hpp/.cpp (PR31/32) | codec-av1/algorithms + cuda backend | Separate generic driver/stream/alloc/events from AV1 wire/geometry/selection |
| research/g06i/batch/adaptive_score.cu | codec-av1/algorithms/cuda | Reuse pinned arithmetic; compiler/oracle scripts remain research |
| key_encoder.cpp / inter_controller.inc / future motion_controller.inc | codec-av1/graph + algorithms | Actual graph producer, codec-owned contextual decisions; coordinate N03 |
| key_session.cpp / encoder.h | integration | Stable public API, compose planner/runtime/backend |
| gav1_core currently PUBLIC gav1_data | split runtime and codec targets | Remove codec dependency from generic runtime; compatibility targets/aliases as needed |
| native/tests | tests | Preserve existing test invocation and add graph/actual codec/resource cases |

## Migration order
1. Reconcile exact existing PR stack and N03 committed state; preserve
   receipts, no file moves in concurrent worktree.
2. Define minimal neutral contracts and CMake dependency checks; split
   target source lists first, existing paths can remain temporarily.
3. Split codec adapters from execution primitives on actual mixed vertical
   slice; native CPU/GPU dispatch through common contract.
4. Move sources incrementally after target dependencies and exact tests
   pass, keep stable ABI/build/test entry; no repository split.
5. Remove obsolete fixed production paths only after real parity;
   retain low-resource compatibility tests and historical oracle.

This structure is a proposal, not a completed refactor. No empty module
scaffolding or generalized API implementation just to match the tree.

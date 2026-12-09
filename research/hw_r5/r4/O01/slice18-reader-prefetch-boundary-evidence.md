# O01 slice18 — guarded existing-copy prefetch and reader-proof boundary

Source head after three tested-blob updates: 9a4a805b79de3f84f92312a2859b130428d48c88. V100 staged native tree bf4aa7f9a5041ca15c0a55245a309e21e5b2c31d; prefetched source blob 1aaf00d7b7a6019b1788918ee46e043059001d1c, contract e8887e9913b29192e2b13dfc06df6d4f4d901cef, real consumer dfaf600968051c3c7e505bed699e3fc806bfa87d. All three GitHub blob readbacks match tested local blobs. Integrated staging started from slice15 native a698caf61d45c5262b1e96e91c2ea5813e04f567, incorporated previously qualified slice16/17 consumer blobs, then applied these three path-local changes. No shared execution/provider writes. Exact committed native tree reconciliation still required at cumulative integration handoff.

First V100 job_01M9C3YN1F00S7RZGT1HPJ4B5X returned SHARED_BUSY before source changes or resource use. Standalone local strict C++20 build of exact prefetch source with reduced matching declaration headers: 12/12 structural checks, not integrated qualification. After lease became available, job_01M9C41NFZ00Z8CQNNCGCB08GT exit0, evidence /home/cc/build/hw-r5-r4-o01-integrated.wdHsPg/reader-prefetch.DIilM0. Strict Release build and 56/56 integrated CTest. Both graph families reject unsupported separate_provider_event declaration and no fabricated logical baseline while retaining terminal proof path. Prefetch analysis now rejects duplicate predecessors, missing/mismatched transfer routes, non-DMA engines, and bounds the link set. This is a bounded advisory structural check, not a replacement for checked execution or proof authority.

## Actual paired observations

Two frozen input regions per graph family; existing-copy barrier vs rolling execution. Same matched semantic work, route counts, transfer bytes, host/device resident bytes, exact independent output digest, proof/retirement counts per pair.

| Family | Region | Barrier ms | Rolling ms | Early copies barrier/rolling |
|---|---|---:|---:|---:|
| chain | 420 | 28.296288 | 27.309590 | 0/3 |
| chain | 550 | 28.302646 | 26.967168 | 0/3 |
| boundary | 420 | 41.773105 | 39.821471 | 0/1 |
| boundary | 550 | 41.782448 | 39.770376 | 0/1 |

8 mixed executions, 768 proofs, 720 retirements, 4 paired exact independent digests; 8 actual early planned copies/4 MiB total in rolling, none in barrier; 48 malformed/budget rejection checks across eight runs. CPU wake regression 32 executions/96 proofs/128 retirements, exact terminal zero. Combined 40 actual runs/864 proofs/848 retirements. Frozen media and binaries SHA256 verified before/after. Peak sampled GPU 323 MiB; eight-core affinity, shared and project lease, idle GPU before/after each mixed run and final zero utilization/memory, swap unchanged.

Measured whole rolling-vs-barrier timing only, roughly 3.5–4.8% lower elapsed time for these four pairs, not an isolated prefetch-rule speedup, statistical claim or universal preference. Existing planned copies may overlap only under checked dependencies and slot/credit authority. Independent speculative prefetch and independent earlier last-reader release remain unqualified/unsupported under the current provider seam, not silently implemented. Retain baseline and capability-specific admissibility, negative evidence and explicit no-match; O04 must select legal strategies by concrete task and measured context. No default change, no node promotion, no O04 dispatch.

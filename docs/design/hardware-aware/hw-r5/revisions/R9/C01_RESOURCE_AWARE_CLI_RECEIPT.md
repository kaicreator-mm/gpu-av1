# C01 — resource-aware native CLI route and actual busy fallback

Status: bounded CLI route implemented and actual CPU/default + GPU-busy fallback verified. Physical admitted launcher arm not yet exercised. Existing scalar/CTA/CTA+quant kernels unchanged, no new scheduler or performance claim.

## Actual attempts and decisions
- job_01M9Y39C4F009YZAXA4HR48A74: V100 foreign PID633871 13538MiB, total13541MiB/free2604MiB, utilization44%, pswpin0/pswpout13966. Verified existing three-mode residual PTX SHA256 a2fb7f7063d04692a72a448fd7419ed4e2b531edfdec58b24410e09ef82558d7. No physical benchmark while occupied. Read actual thirteen-node DAG and B01/B02/C02/C03 receipts: B01 has correct captured/native ME results but no isolated matched shape/CPU comparison; B02 has complete selected optimize_b and physical RDOQ negative throughput but no separately exported rate/dist equality; C01 has device ownership, version and drain evidence, but current physical service metrics do not separately measure all transfer/assembly/caller-wait terms. Keep these gates open instead of changing the acceptance contract. Identified missing actual pre-dispatch resource-aware CLI: prior shell experiments manually admitted GPU and exited42 on busy.
- Added native/modules/codec-av1/svt_port/run_native_r9.py (Python standard library, Linux). Default native executes supplied patched SVT binary with original CLI arguments unchanged, no GPU discovery or lease. Explicit residual diagnostic mode0/1/2 validates pinned ME/residual PTX hashes, opens existing shared/project lease paths with no-follow and nonblocking exclusive lock, verifies regular file/inode identity, checks no foreign GPU compute apps, passes inherited lock FDs and exact diagnostic mode/limit/shadow settings to actual existing bridge. On unavailable/busy resource, release partial admission before starting original CPU path, log requested/effective route and reason. Scrub inherited R9/R8_SVT diagnostic settings, fake-driver LD_LIBRARY_PATH/preload/audit from both arms. Wrong/missing artifact configuration fails closed; no CPU retry of an admitted failed encoding, child exit propagated. Scope is existing single-V100 host and pinned diagnostic residual module, not generalized hardware discovery, automatic profitability selection or frozen release. Caller supplies existing exact built SVT and DSO paths; launcher pins PTX content, does not independently attest executable/DSO identity. It does not add a physical mode for ME-only or standalone RDOQ; existing experiment commands remain available.
- job_01M9Y3BMPX00GVHY23Z3MT6YAZ: Python syntax compile passed. Actual BBB48 P10/Misty24 P8 complete encodes,1080p30 CRF36 lp2, bounded nice10/taskset0-3. For each source default native and explicit residual mode2 request; default reason DEFAULT and busy reason LEASE_BUSY, both effective native. Injected stale R9 diagnostic env and test-only driver library path to verify clean launch. Four complete IVF byte-exact pinned historical native,144 aggregate encoded frames. Both busy requests refused shared lease without waiting or GPU context creation. Foreign PID633871 unchanged. No timing qualification.
- job_01M9Y3DJ4D001M59TEZ4BMSKQV: deliberately invalid residual PTX rejected with exit2 before encoder/output creation; child exit1 propagated using /bin/false as synthetic child; four actual CPU logs contain no device diagnostics. Swap counters unchanged0/13966. Source SHA256 b4d71f8d21045c981fce564cc128212a819ac0c4d6aff99bb07e254ffb9024c5, commit 2e200466dadccf71c6b0aecc8e786942f4585ab0. Logs /home/cc/build/r9-full.ZNRBFb/*-route-{native,residual}.log. No new C++ source/build or full CTest; prior75/75 inherited. Relay only transport.

## Usage on existing V100 host
Native default:
```sh
python3 native/modules/codec-av1/svt_port/run_native_r9.py --svt /home/cc/build/r9-a02.3ySvgb/source/Bin/Release/SvtAv1EncApp -- -i input.yuv -b output.ivf -w 1920 -h 1080 --fps 30 --preset 10 --crf 36
```
Explicit bounded residual diagnostic (mode0 scalar,1 warp DCT,2 warp DCT/quant):
```sh
python3 native/modules/codec-av1/svt_port/run_native_r9.py \
  --svt /home/cc/build/r9-a02.3ySvgb/source/Bin/Release/SvtAv1EncApp \
  --route residual --cta 2 --limit 2048 --shadow \
  --device-lib /home/cc/build/r9-full.ZNRBFb/build/modules/codec-av1/svt_port/libr9_me_native_device.so \
  --me-ptx /home/cc/build/r9-b01.nmdqlx/me_batch.ptx \
  --residual-ptx /home/cc/build/r9-residual-quant.UPnkqo/fused_residual.ptx \
  -- -i input.yuv -b output.ivf -w 1920 -h 1080 --fps 30 --preset 10 --crf 36
```
A successful CPU fallback is not a successful physical arm: inspect R9_ROUTE and actual R9_RESIDUAL_LIVE selected count. Do not benchmark a shadow arm as replacement. No automatic GPU default because current measured physical routes slower than native.

## Experience / next
- Resource-aware scheduling should be admission before starting the actual encoder, not spinning on an unavailable GPU or retrying after partially written output. Native SIMD route is the current default; explicit diagnostic choice remains measurable. Actual busy fallback now available as a reusable executable entry. Preserve prior evidence; no further speculative variants. Main remaining blockers: physical three-mode same-input residual replay and native live validation, meaningful timing separation/matched work, isolated ME performance. DAG gates unchanged3/13; no holdout, #188 budget, formal qualification or release.

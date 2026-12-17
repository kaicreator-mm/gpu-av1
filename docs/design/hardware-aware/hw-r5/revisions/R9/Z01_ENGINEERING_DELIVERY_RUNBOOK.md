# HW-R5 R9 engineering delivery — native SVT and bounded GPU research

## Status and use
Engineering scope: native SVT-AV1 2.3.0 CLI/API, R8 typed scheduling/residency integration, real bounded HME/Fullpel/RDOQ/residual fusion, reference/credit lifetime, CPU fallback, fault isolation and reusable diagnostic tools. No tested GPU route meets the original 1.10x useful throughput gate. **Use native CPU by default.** GPU routes remain opt-in diagnostics, not competitive or released candidates. F01 status NOT_READY; #188 remains separate.

## Build and reproduce
Check out the exact research snapshot `7b34acca7cd33e218f5e468091cd6f88d2570cec` for the measured code. The subsequent F01/Z01 commits add research delivery metadata, not a new measured binary.
From repository root, on Linux with GCC/G++ C++20, CMake, Ninja, NASM, Python >=3.11, curl/tar and FFmpeg (libdav1d and libaom-av1 for smoke), use the source-pinned private build:
```sh
P=native/modules/codec-av1/svt_port
bash "$P/build_pinned_svt.sh" /path/to/new-private-build /path/to/svt-av1_2.3.0+dfsg.orig.tar.xz 4
bash "$P/smoke_pinned_svt.sh" /path/to/new-private-build /path/to/new-smoke-output
```
The archive hash is 815e88cc539c41b8ebd1a6f362f82ab510147635fc6c3edfa35edcfbed302cd8; use the original upstream license/patent files. The A01 script applies the existing PRE bridge and supports the conditional CMake 4 compatibility floor; this builds the native CPU path, **not the complete live R9-patched SVT tree**. A01_PINNED_BUILD_RECEIPT.md records the verified fresh build and its tool versions. Reuse a private source tree, never overwrite R8 or the system SVT installation.

For the R9 host integration/device bridge, point to the exact pinned upstream source tree used for generated functions, not the later traced/live-modified A02 tree. Build separately from the private SVT app:
```sh
cmake -S native -B /path/to/r9-host-build -DCMAKE_BUILD_TYPE=Release \
  -DGAV1_R9_SVT_HOST=ON -DGAV1_R9_LIVE_DEVICE_TEST=ON \
  -DR9_SVT_SOURCE=/path/to/private-build/source
cmake --build /path/to/r9-host-build --parallel 4
ctest --test-dir /path/to/r9-host-build --output-on-failure
```
The recorded 75-test configuration additionally supplies the actual nonholdout capture pairs in R9_ME_TRACES, R9_FULLPEL_TRACES, R9_RDOQ_TRACES, R9_FUSED_TRACES and R9_DCT_TRACES; without these optional paths the suite has fewer tests. Physical targets are opt-in and never run by CTest. Reconstruct the native live integration on a private tree using the actual patch scripts and their ordered predecessor receipts (A02 trace/stage; C02 live ME/native arenas/segment/cache/group/physical/fullpel; C03 live RDOQ/fused/residual; D01 native fallback), with precondition checks at each step; do not blindly apply patches to arbitrary SVT versions. SM70 PTX generation scripts live under me/, rdoq/, fused/ and fused/transform/. This delivery reuses the verified existing live build; a one-command clean rebuild of every live patch/PTX is not established by Z01. Do not represent a fresh A01 build as GPU-capable R9. The exact observed V100 binaries, PTX and source/config identities are in F01_NO_CANDIDATE_FREEZE.json, verify_owner_cost_r9_v100.json and verify_combined_fused_r9_v100.json; historical runs retain their own manifests. Re-pin any regenerated artifact and revalidate affected scope rather than silently reusing old hashes.

## Run on the existing validated V100 host
```sh
P=/home/cc/build/r9-full.ZNRBFb/native/modules/codec-av1/svt_port
APP=/home/cc/build/r9-a02.3ySvgb/source/Bin/Release/SvtAv1EncApp
LIB=/home/cc/build/r9-full.ZNRBFb/build/modules/codec-av1/svt_port/libr9_me_native_device.so
ME=/home/cc/build/r9-b01.nmdqlx/me_batch.ptx
RES=/home/cc/build/r9-residual-quant.UPnkqo/fused_residual.ptx
python3 "$P/run_native_r9.py" --svt "$APP" -- \
  -i input.yuv -b native.ivf -w 1920 -h 1080 -n 180 --fps 30 --preset 10 --crf 36 --lp 2
# Only for explicit bounded diagnostics with admitted hardware; use a new output file.
python3 "$P/run_native_r9.py" --svt "$APP" --route residual --cta 2 --limit 256 --shadow \
  --device-lib "$LIB" --me-ptx "$ME" --residual-ptx "$RES" -- \
  -i input.yuv -b shadow.ivf -w 1920 -h 1080 -n 180 --fps 30 --preset 10 --crf 36 --lp 2
```
Input is raw 8-bit YUV420; tested native panels BBB P10 and Misty P8, 1080p30 CRF36 lp2, short and 180-frame windows. The launcher only exposes native and residual routes; actual ME-only/standalone/combined diagnostics use the preserved runners and explicit manifests. Before any diagnostic, verify the executable, shared library and PTX identities against the matching manifest; the launcher itself pins PTX, not all binary hashes. It uses the existing shared and project lease files and refuses busy/unavailable GPUs; no new lock namespace or busy wait. A CPU fallback is identified by R9_ROUTE effective=native, and is not a physical pass. A physical run needs positive actual device/owner work counters, shadow checks where requested, exact output and terminal zero. The direct physical launcher admitted branch has not itself been exercised; equivalent physical admission/provider functionality was measured via the existing pinned diagnostic runners. There is no default GPU adoption or transparent CPU retry after a failed admitted encode.

## Rollback and boundaries
Run the same CLI with native route (default), use a fresh output path, and remove experimental R9 environment settings from any direct native invocation. The launcher scrubs R9/R8_SVT and LD overrides. Preserve failed output and logs for diagnosis; do not retry on the same partially written file. R8 and unmodified upstream source remain untouched. Do not deploy shared libraries from test-only fake-driver directories. Actual GPU scope is bounded selected HME/Fullpel windows and supported TXB chains, native reference/mode/rate control/entropy and reconstruction retained. No MCTF, full GPU pipeline, all TXB variants, generalized hardware or positive live overlap guarantee.

## Evidence and next research
See TASK_DAG.json and each node receipt; F01_NO_CANDIDATE_FREEZE.json indexes the frozen research commit and formal obligations. D01 same-work independent resident GPU replay mixed vs serial 1.11052x, not native encoding speed. E01 six live route medians 0.970457/0.873074/0.850049/0.751966/0.810175/0.810226 vs original CPU; all24 paired results below1.10x. Actual two-panel relative quality loss and bytes delta zero; no formal BD-rate curve. Preserve the negative results, stop speculative local tuning. A future architecture experiment should change the native-ready ownership and frame/coeff data residence boundary, measure same-work transfer and useful throughput, and admit only legal independent work. No new version, candidate or release is implied by this closure. #188 remains NOT_QUALIFIED, original54 formal encodes preserved, no sealed holdout use by R9.

## Post-closeout documentation supplement
- [Architecture and reusable assets](ARCHITECTURE_AND_ASSET_GUIDE.md): ownership, data flow, reusable modules, measured bottlenecks and negative results.
- [Follow-up optimization roadmap](FOLLOWUP_OPTIMIZATION_ROADMAP.md): prioritized O01–O09 proposals, dependencies, measurement and stopping criteria.
Documentation only; R9 remains closed, no R10 activation or new benchmark.

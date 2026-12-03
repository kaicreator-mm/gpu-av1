# G06-F D02 — pinned CPU baselines and RD harness

This lane prepares a reproducible CPU encoder/decoder baseline and a small quality harness. It is intentionally separate from F01 and F03 and must not use the V100 GPU.

## Pinned sources

- SVT-AV1 v4.3.1 — commit 462771f87694e959cc1d3f9addde23d7015662e3 — production CPU encoder comparator.
- libaom v3.15.3 — commit b141d9c45db236335351c8a4b2a14b3ade27c937 — independent encoder/decoder. This is the selected patch successor in the v3.15 line, per the independent admission contract.
- dav1d 1.5.5 — commit 6c7bee685677fd997a431302be4fea8ea4017606 — independent decoder.
- AV1 methodology: AOM CTC v7.0. Do not label AV2 CTC v8/v9 as AV1 CTC.

The source commit, tree, deterministic git-archive SHA256, compiler/tool versions, build flags and installed executable hashes are recorded by the build process. The x86 SVT-AV1 build requires NASM >=2.14; the build script accepts a private NASM binary directory through D02_NASM_DIR. CMake, Meson and Ninja are installed into a private virtual environment from pinned wheels. All tools install into a private prefix under the selected work directory; no system FFmpeg or libraries are replaced.

## Initial scope

1. Build the three pinned tools with CPU-only settings.
2. Generate four deterministic 192x256, 8-bit 4:2:0 synthetic clips: natural-motion-like, screen/animation-like, texture/noise-like and scene-change-like. These are functional inputs, not a licensed real-world quality corpus.
3. Independently decode encoded streams with libaom and dav1d; compare decoded frame bytes.
4. Record per-plane PSNR, block-window SSIM, bytes and rate. BD-rate is permitted only with at least four overlapping points and no extrapolation.
5. Prepare a per-clip license manifest for any later AOM/Xiph CTC material. No large corpus is downloaded here. A clip with unverified rights stays excluded.

## Execution

On the CPU host, run:

    ./research/g06f/d02/build-baselines.sh

Set D02_WORK_ROOT to a durable build location if needed. If the V100 cannot reach GitHub/PyPI, stage the three archives named in source-manifest.tsv plus the pinned tool wheels, then set D02_SOURCE_ARCHIVE_DIR, D02_WHEEL_DIR and D02_OFFLINE=1. The script verifies each archive SHA256, Git commit and tree against the committed manifest before extracting. It uses CPU-only compilation and records exact source/build evidence. Do not run the script on the V100 concurrently with a timed F03 GPU benchmark; CPU compilation can perturb GPU-host scheduling and measurements.

Generate the functional-only inputs with:

    python3 research/g06f/d02/generate_synthetic.py --out-dir ./d02-inputs

measure_rd.py and bd_rate.py consume raw decoded YUV and the resulting point records. The initial 192x256 results are diagnostic only and are not a general AV1 quality claim.

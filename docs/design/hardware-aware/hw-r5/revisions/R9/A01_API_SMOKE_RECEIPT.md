# A01 native API baseline — partial implementation

Status: ACTUAL_PUBLIC_API_PASS / PINNED_SOURCE_BUILD_OPEN. No new GPU dispatch; no formal qualification.

Actual local container package libsvtav1enc-dev/libsvtav1enc2 2.3.0+dfsg-1, pkg-config SvtAv1Enc 2.3.0; installed library SHA256 48713dd9caf08909462bad0274cc9d9b249ccf836a9be72fd731f8d8096c4d35. This is the installed distribution package, NOT a rebuilt copy of the pinned archive. Original native library selected AVX512 in this host; not a matched AVX2 speed comparison. Public API smoke only, not a production CLI, not a streaming/backpressure qualification.

Source native/modules/codec-av1/svt_port/svt_api_smoke.c exact Git blob 427d6ee43002f2f5a667bb2a837647471aaa9889, SHA256 53a1ac21569708096123ff7b24ca123a5f3b18637d556607bed434fb1eb531a0. Local build:
```sh
cc -std=c11 -O2 -Wall -Wextra -Werror $(pkg-config --cflags SvtAv1Enc) svt_api_smoke.c $(pkg-config --libs SvtAv1Enc) -o svt_api_smoke
timeout 45 ./svt_api_smoke baseline.ivf
timeout 45 ./svt_api_smoke repeat.ivf
cmp baseline.ivf repeat.ivf
for dec in libdav1d libaom-av1; do
  ffmpeg -nostdin -v error -xerror -threads 1 -c:v "$dec" -i baseline.ivf -pix_fmt yuv420p -f rawvideo "$dec.yuv"
done
cmp libdav1d.yuv libaom-av1.yuv
test "$(stat -c%s libdav1d.yuv)" -eq $((1920*1080*3/2*12))
```
Actual terminal rc0 all commands. Two deterministic synthetic 1920x1080 30fps 8bit 420 P10 CRF36 native encodes, lp2 (maps to level_of_parallelism 2), 12 input frames and 12 packets each, payload22051, EOS drained, API deinit returned success. IVF packet order timestamps are test-only synthetic ordinal, not general SVT PTS mapping. Both IVF SHA256 93ceb36ae2bc89e994ad63b0f3be99608c8cd63f1883f8bd56b6391783e0be12. Both decoder raw output SHA256 0c698f15a57e9e81d683ef25da6ed6297d58aa9f1c2d65cc6135c53134fd6c62; verified full 12-frame extent. Warnings: lp deprecation and unable to set thread priority; no performance inference.

Attempts: Gateway job_01M9V1FHX500HHXTAVRQK6ZKRW timed_out, no output/exit code. Container archive HEAD request DNS failure (curl rc6); NASM absent locally. No new source archive acquisition, no pinned build or optional bridge invocation this turn. Reused local installed library to validate stable API boundary without altering R8 or repeating PRE HME test. Do not count this as A01 completion: full pinned source acquisition/build, private CLI and affected optional bridge still pending; prior PRE actual full source proof retained but not interchangeable with new build entry. Keep V100 free and continue offline implementation as allowed by DAG when A01 has actual source baseline. No #188 budget or sealed source use.

#!/usr/bin/env bash
# A01 private-build smoke, CPU only; never launches CUDA.
set -euo pipefail
if (( $# != 2 )); then echo "usage: $0 PRIVATE_BUILD NEW_OUTPUT_DIRECTORY" >&2; exit 2; fi
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
build="$(cd -- "$1" && pwd)"
out="$2"
[[ ! -e "$out" && ! -L "$out" ]] || { echo 'output exists' >&2; exit 2; }
(cd "$build"; sha256sum -c BUILD_SHA256SUMS)
umask 077
mkdir -- "$out"
out="$(cd -- "$out" && pwd)"
cd "$out"
app="$build/source/Bin/Release/SvtAv1EncApp"
lib="$build/source/Bin/Release"
unset R8_SVT_DEMO_LIB R8_SVT_DEMO_BACKEND R8_SVT_DEMO_GPU_ADMITTED
export LD_LIBRARY_PATH="$lib"
# Fresh source build verification; do not compare timing to the old host.
ffmpeg -nostdin -v error -threads 1 -f lavfi -i testsrc2=size=1920x1080:rate=30 -frames:v 12 -pix_fmt yuv420p -f rawvideo sample.yuv
opts=(-i sample.yuv -w 1920 -h 1080 -n 12 --fps 30 --preset 10 --crf 36 --lp 2)
timeout 60 "$app" "${opts[@]}" -b native.ivf >native.log 2>&1
R8_SVT_DEMO_LIB="$build/r8-svt-demo.so" R8_SVT_DEMO_BACKEND=cpu timeout 60 "$app" "${opts[@]}" -b bridge.ivf >bridge.log 2>&1
calls="$(grep -c 'R8_SVT_DEMO backend=cpu.*commit=1' bridge.log)"
(( calls > 0 ))
cmp native.ivf bridge.ivf
echo "CPU_BRIDGE_EXACT calls=$calls"
# Exercise public API against the same freshly built private DSO.
cc -std=c11 -O2 -Wall -Wextra -Werror -I "$build/source/Source/API" "$here/svt_api_smoke.c" -L "$lib" -lSvtAv1Enc -o svt_api_smoke
ldd ./svt_api_smoke | grep -F "$lib/libSvtAv1Enc.so"
timeout 60 ./svt_api_smoke api.ivf >api.log 2>&1
tail -1 api.log
for arm in bridge api; do
  for dec in libdav1d libaom-av1; do
    ffmpeg -nostdin -v error -xerror -threads 1 -c:v "$dec" -i "$arm.ivf" -pix_fmt yuv420p -f rawvideo "$arm-$dec.yuv"
  done
  cmp "$arm-libdav1d.yuv" "$arm-libaom-av1.yuv"
  test "$(stat -c%s "$arm-libdav1d.yuv")" -eq $((1920*1080*3/2*12))
done
sha256sum sample.yuv native.ivf bridge.ivf api.ivf *.yuv | sort -u > SMOKE_SHA256SUMS
cat SMOKE_SHA256SUMS
echo PINNED_SVT_CPU_SMOKE_PASS

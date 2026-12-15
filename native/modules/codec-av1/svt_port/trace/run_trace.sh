#!/usr/bin/env bash
set -euo pipefail
if (( $# != 3 )); then echo "usage: $0 A01_PRIVATE_BUILD TRACE_SOURCE NEW_OUTPUT" >&2; exit 2; fi
base="$(cd "$1" && pwd)/source/Bin/Release/SvtAv1EncApp"
trace="$(cd "$2" && pwd)/Bin/Release/SvtAv1EncApp"
out="$3"
[[ ! -e "$out" ]] || exit 2
umask 077; mkdir "$out"; cd "$out"
unset R8_SVT_DEMO_LIB R8_SVT_DEMO_BACKEND R8_SVT_DEMO_GPU_ADMITTED R9_TRACE_DIR LD_LIBRARY_PATH
for case in bbb-p10 misty-p8; do
  case "$case" in
    bbb-p10) media=/home/cc/media/hw-r5-r5-b00-tuning/bbb-full.mp4; preset=10; frames=48;;
    misty-p8) media=/home/cc/media/hw-r5-r5-b00-tuning/Misty_river_47_seconds.webm; preset=8; frames=24;;
  esac
  mkdir "$case"; cd "$case"
  ffmpeg -nostdin -v error -threads 1 -filter_threads 1 -ss 2 -i "$media" -vf 'scale=1920:1080,fps=30' -frames:v "$frames" -pix_fmt yuv420p -f rawvideo sample.yuv
  test "$(stat -c%s sample.yuv)" -eq $((1920*1080*3/2*frames))
  opts=(-i sample.yuv -w 1920 -h 1080 -n "$frames" --fps 30 --preset "$preset" --crf 36 --lp 2)
  # Baseline timing/profiling is separate from instrumented run.
  if command -v perf >/dev/null; then
    if perf record -q -e cpu-clock:u -F 199 -o profile.data -- "$base" "${opts[@]}" -b native.ivf >native.log 2>&1; then
      perf report --stdio --no-children --percent-limit 1 --sort dso,symbol -i profile.data >profile.txt 2>&1 || true
    else
      echo PERF_UNAVAILABLE; rm -f native.ivf
      timeout 60 "$base" "${opts[@]}" -b native.ivf >native.log 2>&1
    fi
  else
    timeout 60 "$base" "${opts[@]}" -b native.ivf >native.log 2>&1
  fi
  mkdir traces
  R9_TRACE_DIR="$PWD/traces" timeout 90 "$trace" "${opts[@]}" -b trace.ivf >trace.log 2>&1
  cmp native.ivf trace.ivf
  for dec in libdav1d libaom-av1; do
    ffmpeg -nostdin -v error -xerror -threads 1 -c:v "$dec" -i trace.ivf -pix_fmt yuv420p -f rawvideo "$dec.yuv"
  done
  cmp libdav1d.yuv libaom-av1.yuv
  test "$(stat -c%s libdav1d.yuv)" -eq $((1920*1080*3/2*frames))
  echo "CASE=$case BITEXACT_AND_DUAL_DECODE_PASS"
  sha256sum sample.yuv native.ivf trace.ivf libdav1d.yuv traces/*
  tail -n 1 traces/*.csv
  if test -f profile.txt; then head -28 profile.txt; fi
  rm libdav1d.yuv libaom-av1.yuv
  cd ..
done
echo A02_TRACE_ENCODE_PASS

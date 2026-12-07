#!/usr/bin/env bash
# Invoke from this exact repository checkout. Supply the already pinned
# algorithm library, two-frame small input and four-frame HD input.
set -euo pipefail
test "$#" = 4
alg=$(realpath "$1"); small=$(realpath "$2"); hd=$(realpath "$3"); out=$(realpath -m "$4")
mkdir -p "$out"
echo "3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe  $alg" | sha256sum -c -
echo "b422499a5225796bcc20cc092c9c6fd1b9b71e52c5c79cbe62dcd068d5488b96  $small" | sha256sum -c -
echo "0aed5919cdebf1fa70d13c9e126600ad67ef183c8e35a1d34f8050597a820daa  $hd" | sha256sum -c -
cat "$small" "$small" > "$out/small4.yuv"
cat "$small" "$small" "$small" > "$out/small6.yuv"
cat "$hd" > "$out/hd6.yuv"
head -c 6220800 "$hd" >> "$out/hd6.yuv"
cmake -S native -B "$out/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$out/build" -j1
ctest --test-dir "$out/build" --output-on-failure
cc -std=c11 -Wall -Wextra -Wpedantic -Werror -I native/include native/tests/session_real.c -L "$out/build" -Wl,-rpath,"$out/build" -lgav1_encoder -lgav1_data -o "$out/session_real"
cpu=$(python3 -c 'import os;print(min(os.sched_getaffinity(0)))')
export OMP_NUM_THREADS=1
for row in "small 640 384 4 $out/small4.yuv 3" "hd 1920 1080 4 $hd 4" "small6 640 384 6 $out/small6.yuv 6" "hd6 1920 1080 6 $out/hd6.yuv 6"; do
 read -r n w h frames src gop <<< "$row"
 taskset -c "$cpu" "$out/session_real" "$alg" "$src" "$w" "$h" "$frames" "$gop" "$out/$n-session"
 taskset -c "$cpu" "$out/build/inter_real" "$alg" "$src" "$w" "$h" "$out/$n-serial" chain "$frames" "$gop"
 cmp "$out/$n-session.ivf" "$out/$n-serial.ivf"
 cmp "$out/$n-session.yuv" "$out/$n-serial.yuv"
 for decoder in libaom-av1 libdav1d; do
  taskset -c "$cpu" ffmpeg -hide_banner -loglevel error -nostdin -n -threads 1 -c:v "$decoder" -i "$out/$n-session.ivf" -map 0:v:0 -pix_fmt yuv420p -f rawvideo "$out/$n-$decoder.yuv"
  cmp "$out/$n-session.yuv" "$out/$n-$decoder.yuv"
 done
done

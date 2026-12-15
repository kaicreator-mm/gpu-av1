#!/usr/bin/env bash
# A01: deterministic source acquisition and private upstream build.
# No system install, no GPU dispatch, no mutation of the R8 encoder.
set -euo pipefail
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd -- "$here/../../../.." && pwd)"
url='https://deb.debian.org/debian/pool/main/s/svt-av1/svt-av1_2.3.0+dfsg.orig.tar.xz'
expected='815e88cc539c41b8ebd1a6f362f82ab510147635fc6c3edfa35edcfbed302cd8'
usage() {
    printf 'Usage: bash %s WORKDIR [LOCAL_SOURCE_ARCHIVE] [JOBS]\n' "$0"
    printf 'WORKDIR must not exist. Native SVT path is default; R8 demo bridge is optional and CPU-only for smoke.\n'
}
if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then usage; exit 0; fi
if (( $# < 1 || $# > 3 )); then usage >&2; exit 2; fi
work="$1"
archive="${2:-}"
jobs="${3:-2}"
[[ "$jobs" =~ ^[1-9][0-9]*$ ]] && (( jobs <= 16 )) || { echo 'invalid jobs (1..16)' >&2; exit 2; }
[[ ! -e "$work" && ! -L "$work" ]] || { echo 'WORKDIR must not exist' >&2; exit 2; }
if [[ -n "$archive" ]]; then
    [[ -f "$archive" ]] || { echo 'archive missing' >&2; exit 2; }
    actual="$(sha256sum -- "$archive")"; actual="${actual%% *}"
    [[ "$actual" == "$expected" ]] || { echo 'SVT_SOURCE_SHA256_MISMATCH' >&2; exit 3; }
fi
umask 077
mkdir -- "$work"
work="$(cd -- "$work" && pwd)"
if [[ -n "$archive" ]]; then
    cp -- "$archive" "$work/svt.tar.xz"
else
    curl --fail --location --proto '=https' --connect-timeout 15 --max-time 180 "$url" -o "$work/svt.tar.xz"
fi
printf '%s  %s\n' "$expected" "$work/svt.tar.xz" | sha256sum -c -
for cmd in cmake ninja nasm gcc g++ python3 tar; do
    command -v "$cmd" >/dev/null || { echo "missing build tool: $cmd" >&2; exit 4; }
done
mkdir "$work/source"
tar -xJf "$work/svt.tar.xz" --strip-components=1 -C "$work/source"
grep -q 'project(svt-av1 VERSION 2\.3\.0' "$work/source/CMakeLists.txt"
# Source archive retains upstream license/patent files unchanged.
demo="$repo/research/hw_r5/r9/svt-port-demo"
python3 "$demo/patch_svt.py" "$work/source"
# CMake 4 removed compatibility with policy versions below 3.5.
# The pinned upstream cpuinfo dependency still declares an older minimum.
# Apply a build-only compatibility floor, without editing upstream source.
cmake_compat=()
cmake_version="$(cmake --version | sed -n '1s/^cmake version \([0-9][0-9]*\).*/\1/p')"
[[ "$cmake_version" =~ ^[0-9]+$ ]] || { echo 'unknown CMake version' >&2; exit 4; }
if (( cmake_version >= 4 )); then cmake_compat+=(-DCMAKE_POLICY_VERSION_MINIMUM=3.5); fi
cmake -S "$work/source" -B "$work/build" -G Ninja "${cmake_compat[@]}" \
    -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DBUILD_APPS=ON \
    -DENABLE_AVX512=OFF -DSVT_AV1_PGO=OFF \
    -DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF
cmake --build "$work/build" --parallel "$jobs"
app="$work/source/Bin/Release/SvtAv1EncApp"
test -x "$app"
env -u R8_SVT_DEMO_LIB "$app" --version
g++ -std=c++20 -O2 -Wall -Wextra -Werror -fPIC -shared -pthread \
    -I "$repo/native/include" "$demo/bridge.cpp" "$repo/native/src/executor.cpp" \
    -ldl -o "$work/r8-svt-demo.so"
(
    cd "$work"
    sha256sum svt.tar.xz source/Bin/Release/SvtAv1EncApp \
        source/Bin/Release/libSvtAv1Enc.so.2.3.0 r8-svt-demo.so > BUILD_SHA256SUMS
)
printf 'SVT_PRIVATE_BUILD_PASS %s\n' "$work"

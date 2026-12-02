#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
WORK="$(printenv D02_WORK_ROOT 2>/dev/null || true)"
if [[ -z "$WORK" ]]; then WORK="$HOME/build/gpu-av1-d02"; fi
SRC="$WORK/src"
BUILD="$WORK/build"
PREFIX="$WORK/prefix"
TOOLS="$WORK/tools-venv"
LOG="$WORK/logs"
mkdir -p "$SRC" "$BUILD" "$PREFIX" "$LOG"

JOBS="$(printenv D02_JOBS 2>/dev/null || true)"
if [[ -z "$JOBS" ]]; then JOBS="$(nproc)"; fi
if (( JOBS > 16 )); then JOBS=16; fi
if (( JOBS < 1 )); then echo "invalid D02_JOBS" >&2; exit 2; fi
export CUDA_VISIBLE_DEVICES=""
export CMAKE_BUILD_PARALLEL_LEVEL="$JOBS"

if [[ ! -x "$TOOLS/bin/cmake" ]]; then
  python3 -m venv "$TOOLS"
fi
"$TOOLS/bin/python" -m pip install --disable-pip-version-check --no-input \
  cmake==3.31.6 meson==1.6.1 ninja==1.11.1
export PATH="$TOOLS/bin:$PATH"

fetch_pin() {
  local name="$1" url="$2" tag="$3" commit="$4" dest="$SRC/$name"
  if [[ ! -d "$dest/.git" ]]; then
    git clone --depth 1 --branch "$tag" "$url" "$dest"
  else
    git -C "$dest" fetch --depth 1 origin "$tag"
    git -C "$dest" checkout --detach "$tag"
  fi
  local actual
  actual="$(git -C "$dest" rev-parse HEAD)"
  [[ "$actual" == "$commit" ]] || {
    echo "$name commit mismatch: $actual != $commit" >&2
    exit 3
  }
  git -C "$dest" archive --format=tar HEAD | gzip -n > "$WORK/$name-$tag-source.tar.gz"
  sha256sum "$WORK/$name-$tag-source.tar.gz" | tee "$LOG/$name-source.sha256"
  git -C "$dest" rev-parse 'HEAD^{tree}' > "$LOG/$name-tree.txt"
}

fetch_pin svt-av1 https://github.com/AOMediaCodec/SVT-AV1.git \
  v4.3.1 462771f87694e959cc1d3f9addde23d7015662e3
fetch_pin libaom https://gitlab.com/webmproject/libaom.git \
  v3.15.3 b141d9c45db236335351c8a4b2a14b3ade27c937
fetch_pin dav1d https://github.com/videolan/dav1d.git \
  1.5.5 6c7bee685677fd997a431302be4fea8ea4017606

rm -rf "$BUILD/svt-av1" "$BUILD/libaom" "$BUILD/dav1d" "$PREFIX"
mkdir -p "$PREFIX"
{
  echo "date_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "host=$(hostname)"
  echo "kernel=$(uname -sr)"
  echo "cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | xargs)"
  echo "jobs=$JOBS"
  gcc --version | head -1
  g++ --version | head -1
  cmake --version | head -1
  meson --version
  ninja --version
  python3 --version
} | tee "$LOG/toolchain.txt"

cmake -S "$SRC/svt-av1" -B "$BUILD/svt-av1" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DBUILD_APPS=ON \
  -DBUILD_TESTING=OFF \
  -DBUILD_SHARED_LIBS=OFF \
  -DNATIVE=OFF \
  -DENABLE_AVX512=ON \
  -DEXCLUDE_HASH=ON \
  -DREPRODUCIBLE_BUILDS=ON \
  2>&1 | tee "$LOG/svt-configure.log"
cmake --build "$BUILD/svt-av1" --target SvtAv1EncApp --parallel "$JOBS" \
  2>&1 | tee "$LOG/svt-build.log"
cmake --install "$BUILD/svt-av1" 2>&1 | tee "$LOG/svt-install.log"

cmake -S "$SRC/libaom" -B "$BUILD/libaom" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DENABLE_TESTS=OFF \
  -DENABLE_DOCS=OFF \
  -DENABLE_EXAMPLES=OFF \
  -DENABLE_APPS=ON \
  -DBUILD_SHARED_LIBS=OFF \
  2>&1 | tee "$LOG/libaom-configure.log"
cmake --build "$BUILD/libaom" --target aomenc aomdec --parallel "$JOBS" \
  2>&1 | tee "$LOG/libaom-build.log"
cmake --install "$BUILD/libaom" 2>&1 | tee "$LOG/libaom-install.log"

meson setup "$BUILD/dav1d" "$SRC/dav1d" \
  --buildtype=release --prefix="$PREFIX" \
  -Denable_tools=true -Denable_tests=false -Denable_docs=false \
  -Denable_asm=false -Dbitdepths=8 -Ddefault_library=static \
  2>&1 | tee "$LOG/dav1d-configure.log"
ninja -C "$BUILD/dav1d" -j "$JOBS" 2>&1 | tee "$LOG/dav1d-build.log"
ninja -C "$BUILD/dav1d" install 2>&1 | tee "$LOG/dav1d-install.log"

{
  echo "=== source pins ==="
  for name in svt-av1 libaom dav1d; do
    printf "%s " "$name"
    git -C "$SRC/$name" rev-parse HEAD
    git -C "$SRC/$name" rev-parse 'HEAD^{tree}'
    sha256sum "$WORK/$name-"*-source.tar.gz
  done
  echo "=== binaries ==="
  find "$PREFIX/bin" -maxdepth 1 -type f -print0 | sort -z | xargs -0 -r sha256sum
  echo "=== tool help fingerprints ==="
  for app in SvtAv1EncApp aomenc aomdec dav1d; do
    if [[ -x "$PREFIX/bin/$app" ]]; then
      echo "--- $app ---"
      "$PREFIX/bin/$app" --help 2>&1 | head -25 || true
    fi
  done
} | tee "$LOG/build-manifest.txt"

echo "D02_BUILD_COMPLETE work=$WORK prefix=$PREFIX"

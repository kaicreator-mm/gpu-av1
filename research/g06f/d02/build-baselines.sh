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
ARCHIVE_DIR="$(printenv D02_SOURCE_ARCHIVE_DIR 2>/dev/null || true)"
if [[ -z "$ARCHIVE_DIR" ]]; then ARCHIVE_DIR="$WORK/source-archives"; fi
SOURCE_MANIFEST="$ROOT/source-manifest.tsv"
WHEEL_DIR="$(printenv D02_WHEEL_DIR 2>/dev/null || true)"
OFFLINE="$(printenv D02_OFFLINE 2>/dev/null || true)"
mkdir -p "$SRC" "$BUILD" "$PREFIX" "$LOG" "$ARCHIVE_DIR"

JOBS="$(printenv D02_JOBS 2>/dev/null || true)"
if [[ -z "$JOBS" ]]; then JOBS="$(nproc)"; fi
if (( JOBS > 16 )); then JOBS=16; fi
if (( JOBS < 1 )); then echo "invalid D02_JOBS" >&2; exit 2; fi
export CUDA_VISIBLE_DEVICES=""
export CMAKE_BUILD_PARALLEL_LEVEL="$JOBS"

if [[ ! -x "$TOOLS/bin/cmake" ]]; then
  python3 -m venv "$TOOLS"
fi
if [[ -n "$WHEEL_DIR" ]]; then
  "$TOOLS/bin/python" -m pip install --disable-pip-version-check --no-input \
    --no-index --find-links="$WHEEL_DIR" cmake==3.31.6 meson==1.6.1 ninja==1.11.1
else
  "$TOOLS/bin/python" -m pip install --disable-pip-version-check --no-input \
    cmake==3.31.6 meson==1.6.1 ninja==1.11.1
fi
export PATH="$TOOLS/bin:$PATH"

fetch_pin() {
  local name="$1" url="$2" tag="$3" commit="$4" dest="$SRC/$name"
  local archive="$ARCHIVE_DIR/$name-$tag-source.tar.gz"
  local line="" manifest_name="" manifest_tag="" manifest_commit="" manifest_tree="" manifest_sha=""
  local actual="" tree=""

  if [[ -f "$SOURCE_MANIFEST" ]]; then
    line="$(awk -F '\t' -v n="$name" -v t="$tag" '$1==n && $2==t {print; exit}' "$SOURCE_MANIFEST")"
  fi

  if [[ -f "$archive" ]]; then
    [[ -n "$line" ]] || { echo "source archive has no pinned manifest row: $name $tag" >&2; exit 4; }
    IFS=    actual="$(sha256sum "$archive" | awk '{print $1}')"
    [[ "$actual" == "$manifest_sha" ]] || {
      echo "$name source archive SHA256 mismatch: $actual != $manifest_sha" >&2
      exit 4
    }
    rm -rf "$dest"
    mkdir -p "$dest"
    tar -xzf "$archive" -C "$dest"
    tree="$manifest_tree"
  else
    if [[ "$OFFLINE" == "1" ]]; then
      echo "offline source archive missing: $archive" >&2
      exit 4
    fi
    if [[ ! -d "$dest/.git" ]]; then
      rm -rf "$dest"
      git clone --depth 1 --branch "$tag" "$url" "$dest"
    else
      git -C "$dest" fetch --depth 1 origin "$tag"
      git -C "$dest" checkout --detach "$tag"
    fi
    actual="$(git -C "$dest" rev-parse HEAD)"
    tree="$(git -C "$dest" rev-parse 'HEAD^{tree}')"
    [[ "$actual" == "$commit" ]] || {
      echo "$name commit mismatch: $actual != $commit" >&2
      exit 3
    }
    git -C "$dest" archive --format=tar HEAD | gzip -n > "$archive"
    actual="$(sha256sum "$archive" | awk '{print $1}')"
    if [[ -n "$line" ]]; then
      IFS=$'\t' read -r manifest_name manifest_tag manifest_commit manifest_tree manifest_sha <<< "$line"
      [[ "$actual" == "$manifest_sha" && "$tree" == "$manifest_tree" ]] || {
        echo "$name source archive/tree mismatch against manifest" >&2
        exit 4
      }
    else
      printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$tag" "$commit" "$tree" "$actual" \
        >> "$LOG/source-manifest.generated.tsv"
    fi
  fi

  echo "$commit" > "$LOG/$name-commit.txt"
  echo "$tree" > "$LOG/$name-tree.txt"
  printf '%s  %s\n' "$actual" "$archive" > "$LOG/$name-source.sha256"
  test -f "$dest/CMakeLists.txt" -o -f "$dest/meson.build"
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
  echo "offline=$OFFLINE"
  echo "source_archive_dir=$ARCHIVE_DIR"
  echo "wheel_dir=$WHEEL_DIR"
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
    printf "%s commit=" "$name"
    cat "$LOG/$name-commit.txt"
    printf "%s tree=" "$name"
    cat "$LOG/$name-tree.txt"
    cat "$LOG/$name-source.sha256"
  done
  if [[ -f "$SOURCE_MANIFEST" ]]; then
    cp "$SOURCE_MANIFEST" "$LOG/source-manifest.tsv"
  fi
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
\t' read -r manifest_name manifest_tag manifest_commit manifest_tree manifest_sha <<< "$line"
    [[ "$manifest_name" == "$name" && "$manifest_tag" == "$tag" ]] || {
      echo "$name source manifest identity mismatch" >&2
      exit 4
    }
    [[ "$manifest_commit" == "$commit" ]] || {
      echo "$name manifest commit mismatch: $manifest_commit != $commit" >&2
      exit 4
    }
    actual="$(sha256sum "$archive" | awk '{print $1}')"
    [[ "$actual" == "$manifest_sha" ]] || {
      echo "$name source archive SHA256 mismatch: $actual != $manifest_sha" >&2
      exit 4
    }
    rm -rf "$dest"
    mkdir -p "$dest"
    tar -xzf "$archive" -C "$dest"
    tree="$manifest_tree"
  else
    if [[ "$OFFLINE" == "1" ]]; then
      echo "offline source archive missing: $archive" >&2
      exit 4
    fi
    if [[ ! -d "$dest/.git" ]]; then
      rm -rf "$dest"
      git clone --depth 1 --branch "$tag" "$url" "$dest"
    else
      git -C "$dest" fetch --depth 1 origin "$tag"
      git -C "$dest" checkout --detach "$tag"
    fi
    actual="$(git -C "$dest" rev-parse HEAD)"
    tree="$(git -C "$dest" rev-parse 'HEAD^{tree}')"
    [[ "$actual" == "$commit" ]] || {
      echo "$name commit mismatch: $actual != $commit" >&2
      exit 3
    }
    git -C "$dest" archive --format=tar HEAD | gzip -n > "$archive"
    actual="$(sha256sum "$archive" | awk '{print $1}')"
    if [[ -n "$line" ]]; then
      IFS=$'\t' read -r manifest_name manifest_tag manifest_commit manifest_tree manifest_sha <<< "$line"
      [[ "$actual" == "$manifest_sha" && "$tree" == "$manifest_tree" ]] || {
        echo "$name source archive/tree mismatch against manifest" >&2
        exit 4
      }
    else
      printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$tag" "$commit" "$tree" "$actual" \
        >> "$LOG/source-manifest.generated.tsv"
    fi
  fi

  echo "$commit" > "$LOG/$name-commit.txt"
  echo "$tree" > "$LOG/$name-tree.txt"
  printf '%s  %s\n' "$actual" "$archive" > "$LOG/$name-source.sha256"
  test -f "$dest/CMakeLists.txt" -o -f "$dest/meson.build"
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
  echo "offline=$OFFLINE"
  echo "source_archive_dir=$ARCHIVE_DIR"
  echo "wheel_dir=$WHEEL_DIR"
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
    printf "%s commit=" "$name"
    cat "$LOG/$name-commit.txt"
    printf "%s tree=" "$name"
    cat "$LOG/$name-tree.txt"
    cat "$LOG/$name-source.sha256"
  done
  if [[ -f "$SOURCE_MANIFEST" ]]; then
    cp "$SOURCE_MANIFEST" "$LOG/source-manifest.tsv"
  fi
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
\t' read -r manifest_name manifest_tag manifest_commit manifest_tree manifest_sha <<< "$line"
    [[ "$manifest_name" == "$name" && "$manifest_tag" == "$tag" ]] || {
      echo "$name source manifest identity mismatch" >&2
      exit 4
    }
    [[ "$manifest_commit" == "$commit" ]] || {
      echo "$name manifest commit mismatch: $manifest_commit != $commit" >&2
      exit 4
    }
    actual="$(sha256sum "$archive" | awk '{print $1}')"
    [[ "$actual" == "$manifest_sha" ]] || {
      echo "$name source archive SHA256 mismatch: $actual != $manifest_sha" >&2
      exit 4
    }
    rm -rf "$dest"
    mkdir -p "$dest"
    tar -xzf "$archive" -C "$dest"
    tree="$manifest_tree"
  else
    if [[ "$OFFLINE" == "1" ]]; then
      echo "offline source archive missing: $archive" >&2
      exit 4
    fi
    if [[ ! -d "$dest/.git" ]]; then
      rm -rf "$dest"
      git clone --depth 1 --branch "$tag" "$url" "$dest"
    else
      git -C "$dest" fetch --depth 1 origin "$tag"
      git -C "$dest" checkout --detach "$tag"
    fi
    actual="$(git -C "$dest" rev-parse HEAD)"
    tree="$(git -C "$dest" rev-parse 'HEAD^{tree}')"
    [[ "$actual" == "$commit" ]] || {
      echo "$name commit mismatch: $actual != $commit" >&2
      exit 3
    }
    git -C "$dest" archive --format=tar HEAD | gzip -n > "$archive"
    actual="$(sha256sum "$archive" | awk '{print $1}')"
    if [[ -n "$line" ]]; then
      IFS=$'\t' read -r manifest_name manifest_tag manifest_commit manifest_tree manifest_sha <<< "$line"
      [[ "$actual" == "$manifest_sha" && "$tree" == "$manifest_tree" ]] || {
        echo "$name source archive/tree mismatch against manifest" >&2
        exit 4
      }
    else
      printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$tag" "$commit" "$tree" "$actual" \
        >> "$LOG/source-manifest.generated.tsv"
    fi
  fi

  echo "$commit" > "$LOG/$name-commit.txt"
  echo "$tree" > "$LOG/$name-tree.txt"
  printf '%s  %s\n' "$actual" "$archive" > "$LOG/$name-source.sha256"
  test -f "$dest/CMakeLists.txt" -o -f "$dest/meson.build"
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
  echo "offline=$OFFLINE"
  echo "source_archive_dir=$ARCHIVE_DIR"
  echo "wheel_dir=$WHEEL_DIR"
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
    printf "%s commit=" "$name"
    cat "$LOG/$name-commit.txt"
    printf "%s tree=" "$name"
    cat "$LOG/$name-tree.txt"
    cat "$LOG/$name-source.sha256"
  done
  if [[ -f "$SOURCE_MANIFEST" ]]; then
    cp "$SOURCE_MANIFEST" "$LOG/source-manifest.tsv"
  fi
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
\t' read -r manifest_name manifest_tag manifest_commit manifest_tree manifest_sha <<< "$line"
    [[ "$manifest_name" == "$name" && "$manifest_tag" == "$tag" ]] || {
      echo "$name source manifest identity mismatch" >&2
      exit 4
    }
    [[ "$manifest_commit" == "$commit" ]] || {
      echo "$name manifest commit mismatch: $manifest_commit != $commit" >&2
      exit 4
    }
    actual="$(sha256sum "$archive" | awk '{print $1}')"
    [[ "$actual" == "$manifest_sha" ]] || {
      echo "$name source archive SHA256 mismatch: $actual != $manifest_sha" >&2
      exit 4
    }
    rm -rf "$dest"
    mkdir -p "$dest"
    tar -xzf "$archive" -C "$dest"
    tree="$manifest_tree"
  else
    if [[ "$OFFLINE" == "1" ]]; then
      echo "offline source archive missing: $archive" >&2
      exit 4
    fi
    if [[ ! -d "$dest/.git" ]]; then
      rm -rf "$dest"
      git clone --depth 1 --branch "$tag" "$url" "$dest"
    else
      git -C "$dest" fetch --depth 1 origin "$tag"
      git -C "$dest" checkout --detach "$tag"
    fi
    actual="$(git -C "$dest" rev-parse HEAD)"
    tree="$(git -C "$dest" rev-parse 'HEAD^{tree}')"
    [[ "$actual" == "$commit" ]] || {
      echo "$name commit mismatch: $actual != $commit" >&2
      exit 3
    }
    git -C "$dest" archive --format=tar HEAD | gzip -n > "$archive"
    actual="$(sha256sum "$archive" | awk '{print $1}')"
    if [[ -n "$line" ]]; then
      IFS=$'\t' read -r manifest_name manifest_tag manifest_commit manifest_tree manifest_sha <<< "$line"
      [[ "$actual" == "$manifest_sha" && "$tree" == "$manifest_tree" ]] || {
        echo "$name source archive/tree mismatch against manifest" >&2
        exit 4
      }
    else
      printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$tag" "$commit" "$tree" "$actual" \
        >> "$LOG/source-manifest.generated.tsv"
    fi
  fi

  echo "$commit" > "$LOG/$name-commit.txt"
  echo "$tree" > "$LOG/$name-tree.txt"
  printf '%s  %s\n' "$actual" "$archive" > "$LOG/$name-source.sha256"
  test -f "$dest/CMakeLists.txt" -o -f "$dest/meson.build"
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
  echo "offline=$OFFLINE"
  echo "source_archive_dir=$ARCHIVE_DIR"
  echo "wheel_dir=$WHEEL_DIR"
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
    printf "%s commit=" "$name"
    cat "$LOG/$name-commit.txt"
    printf "%s tree=" "$name"
    cat "$LOG/$name-tree.txt"
    cat "$LOG/$name-source.sha256"
  done
  if [[ -f "$SOURCE_MANIFEST" ]]; then
    cp "$SOURCE_MANIFEST" "$LOG/source-manifest.tsv"
  fi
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

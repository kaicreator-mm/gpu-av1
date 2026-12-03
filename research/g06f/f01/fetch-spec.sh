#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
if [[ $# -gt 0 ]]; then
  DEST="$1"
else
  DEST="$HOME/build/av1-spec-pinned"
fi
COMMIT=4f2ff41559ab4ac241d1957a17e1f1c2814e26d2
mkdir -p "$DEST"
curl -fsSL "https://raw.githubusercontent.com/AOMediaCodec/av1-spec/$COMMIT/09.parsing.process.md" \
  -o "$DEST/09.parsing.process.md"
curl -fsSL "https://raw.githubusercontent.com/AOMediaCodec/av1-spec/$COMMIT/10.additional.tables.md" \
  -o "$DEST/10.additional.tables.md"
python3 "$HERE/extract_cdf_tables.py" --spec-dir "$DEST" --output "$HERE/cdf_tables.json"
sha256sum "$DEST/09.parsing.process.md" "$DEST/10.additional.tables.md" "$HERE/cdf_tables.json"

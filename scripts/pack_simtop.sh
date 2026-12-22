#!/usr/bin/env bash
# Save generated inputs after a successful make sim-verilog.
set -euo pipefail
: "${NOOP_HOME:?set NOOP_HOME to the patched XiangShan checkout}"
out="${1:?provide a new .tar.zst path}"
if [[ "$out" != /* ]]; then out="$PWD/$out"; fi
[[ ! -e "$out" ]] || { echo "output exists: $out" >&2; exit 1; }
patch=$(cd "$(dirname "$0")/../rtl" && pwd)/baseline_to_official8.patch
cd "$NOOP_HOME"
git apply --reverse --check "$patch"
test -s build/rtl/SimTop.sv
test -s build/generated-src/difftest-dpic.cpp
git rev-parse HEAD > build/rtl-revisions.txt
git submodule status >> build/rtl-revisions.txt
sha256sum "$patch" | cut -d' ' -f1 > build/rtl-patch.sha256
cd build
extras=(chisel_db.cpp chisel_db.h constantin.cpp constantin.hpp constantin.txt rtl-revisions.txt rtl-patch.sha256)
find rtl generated-src -type f ! -name '*.fir' ! -name '*.anno.json' -print0 |
    sort -z | xargs -0 sha256sum > rtl-files.sha256
sha256sum "${extras[@]}" >> rtl-files.sha256
tar --exclude='*.fir' --exclude='*.anno.json' -cf - rtl generated-src "${extras[@]}" rtl-files.sha256 |
    zstd -T1 -3 -o "$out"
zstd -t "$out"
sha256sum "$out"

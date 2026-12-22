#!/usr/bin/env bash
# Each backend gets a fresh machine with the same data, code and entry point.
set -euo pipefail
: "${AM_HOME:?}" "${NOOP_HOME:?}" "${NEMU_HOME:?}"
out="${1:?provide a fresh output directory}"
mkdir "$out"
out=$(cd "$out" && pwd)
cd "$(dirname "$0")"
src="$out/tests/tiny_llm"
mkdir -p "$src" "$out/sw/include" "$out/tests/gemv"
cp main.c rvv_tiled.h post.S scale.S mix.S mix.h scale.h post.h fixed_point.h model_weights.h scores.S scores.h project64.S projection.h "$src/"
cp ../gemv/schedule.inc "$out/tests/gemv/"
cp ../../sw/include/xs_vdot.h "$out/sw/include/"
python3 oracle.py "$src/model_data.inc"
printf '#define MODEL_IMAGE 1\n#include "main.c"\n' > "$src/model.c"
sed 's/main.c project64.S/model.c project64.S/' Makefile > "$src/Makefile"
make -C "$src" ARCH=riscv64-xs LINUX_GNU_TOOLCHAIN=1 MARCH=rv64gcv > "$out/build.log" 2>&1
python3 - "$src/build/cie2026-tiny-llm-riscv64-xs.bin" "$out" <<'PY'
from pathlib import Path
import sys
image = Path(sys.argv[1]).read_bytes()
if image.count(b'XSBENCH0') != 1:
    raise SystemExit("Expected one model selector")
for i, name in enumerate(("scalar", "rvv", "vdot", "vdotacc")):
    (Path(sys.argv[2]) / (name + ".bin")).write_bytes(
        image.replace(b'XSBENCH0', f'XSBENCH{i}'.encode()))
PY
pids=()
for name in scalar rvv vdot vdotacc; do
    (
        rc=0
        "$NOOP_HOME/build/emu" -i "$out/$name.bin" --ram-size=256MB --no-snapshot \
            --diff="$NEMU_HOME/build/riscv64-nemu-interpreter-so" > "$out/$name.log" 2>&1 || rc=$?
        echo "$rc" > "$out/$name.exit"
        exit "$rc"
    ) &
    pids+=("$!")
done
status=0
for pid in "${pids[@]}"; do wait "$pid" || status=1; done
python3 check_model.py "$out" || status=1
exit "$status"

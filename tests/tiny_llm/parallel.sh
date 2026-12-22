#!/usr/bin/env bash
# Each backend gets a fresh machine with the same data, code and entry point.
set -euo pipefail
: "${AM_HOME:?}" "${NEMU_HOME:?}"
if [[ "${STANDALONE_ONLY:-0}" != 1 ]]; then : "${NOOP_HOME:?}"; fi
out="${1:?provide a fresh output directory}"
mkdir "$out"
out=$(cd "$out" && pwd)
cd "$(dirname "$0")"
src="$out/tests/tiny_llm"
mkdir -p "$src" "$out/sw/include" "$out/tests/gemv"
cp main.c isqrt.h rvv_tiled.h dot_tiled.h rvv_wide.S rvv_wide.h dot_tree.S dot_tree.h post.S scale.S mix.S mix.h scale.h post.h fixed_point.h model_weights.h scores.S scores.h project64.S projection.h "$src/"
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
# A functional preflight keeps NEMU's instruction-based counters out of RTL logs.
runner="$NEMU_HOME/build/riscv64-nemu-interpreter"
if [[ -x "$runner" || "${CHECK_PROMPTS:-0}" == 1 || "${STANDALONE_ONLY:-0}" == 1 ]]; then
    mkdir "$out/standalone"
    for name in scalar rvv vdot vdotacc; do
        rc=0
        "$runner" -b "$out/$name.bin" > "$out/standalone/$name.log" 2>&1 || rc=$?
        echo "$rc" > "$out/standalone/$name.exit"
    done
    python3 check_model.py --standalone "$out/standalone"
    if [[ "${CHECK_PROMPTS:-0}" == 1 ]]; then
        cp prompts.inc "$src/"
        python3 oracle.py --prompts "$src/prompt_data.inc"
        printf '#define MODEL_PROMPTS 1\n#include "main.c"\n' > "$src/prompts.c"
        sed 's/^NAME = .*/NAME = cie2026-prompts/;s/main.c project64.S/prompts.c project64.S/' Makefile > "$src/Makefile.prompts"
        make -C "$src" -f Makefile.prompts ARCH=riscv64-xs LINUX_GNU_TOOLCHAIN=1 MARCH=rv64gcv > "$out/prompts_build.log" 2>&1
        "$runner" -b "$src/build/cie2026-prompts-riscv64-xs.bin" > "$out/standalone/prompts.log" 2>&1
        grep -q "HIT GOOD TRAP" "$out/standalone/prompts.log"
        grep "PROMPTS_PASS 32 16384" "$out/standalone/prompts.log"
    fi
    if [[ "${STANDALONE_ONLY:-0}" == 1 ]]; then exit 0; fi
fi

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

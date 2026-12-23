#!/usr/bin/env bash
# Use a generated BOS fixture. Keep scalar dot substitutions in the build tree.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source "$here/../tiny_llm/qemu/common.sh"
cp "${1:-$here/step.inc}" "$work/step.inc"
cp "$here/replay.c" "$work/"
cd "$here"
for kernel in project64 reuse128 vdot16_kernels; do
    "${cc[@]}" -E -P "$kernel.S" | substitute_dots > "$work/$kernel.s"
    grep -q '^    TEST_DOT ' "$work/$kernel.s"
    "${cc[@]}" -c "$work/$kernel.s" -o "$work/$kernel.o"
done
run stories -I"$here" "$work/replay.c" "$work"/*.o rvv_wide.S
echo '36 projections across RVV_WIDE, VDOTACC_8 and VDOT16ACC'

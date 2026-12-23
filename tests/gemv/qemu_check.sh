#!/usr/bin/env bash
# Functional check for the six 16x64 kernels, without privileged CSR writes.
# Only temporary copies of the assembly use scalar replacements for dots.
set -euo pipefail
cd "$(dirname "$0")"
source ../tiny_llm/qemu/common.sh
for kernel in gemv schedule vdot16_gemv rvv_wide_unrolled; do
    "${cc[@]}" -E -P "$kernel.S" |
        sed -E '/^[[:space:]]*csrs[[:space:]]+mstatus,[[:space:]]*t6[[:space:]]*$/d' |
        substitute_dots > "$work/$kernel.s"
    if [[ $kernel != rvv_wide_unrolled ]]; then
        grep -q '^    TEST_DOT ' "$work/$kernel.s"
    fi
    "${cc[@]}" -c "$work/$kernel.s" -o "$work/$kernel.o"
done
run gemv qemu_check.c "$work"/*.o
echo "6 kernels, 512 inputs, protected input boundaries"

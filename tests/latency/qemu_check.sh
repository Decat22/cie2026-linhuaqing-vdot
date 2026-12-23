#!/usr/bin/env bash
# QEMU may return zero for cycle. Validate all outputs without timing limits.
set -euo pipefail
cd "$(dirname "$0")"
source ../tiny_llm/qemu/common.sh

check_probe() {
    local suite=$1 src=$2 asm=$3
    sed '/csrs mstatus/d' "$src" > "$work/$suite.c"
    "${cc[@]}" -E -P "$asm" | sed '/csrs[[:space:]]*mstatus/d' |
        substitute_dots > "$work/$suite.s"
    grep -q '^    TEST_DOT ' "$work/$suite.s"
    run "$suite" -DCIE_QEMU_FUNCTIONAL=1 "$work/$suite.c" "$work/$suite.s"
}
check_probe latency main.c latency.S
check_probe acc_chain acc_test.c acc.S
check_probe benchmark ../benchmark/main.c ../benchmark/benchmark.S

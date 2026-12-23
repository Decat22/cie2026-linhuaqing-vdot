#!/usr/bin/env bash
# Mirror the AM tests with temporary RVV/scalar dot replacements in user mode.
set -euo pipefail
cd "$(dirname "$0")"
source ../tiny_llm/qemu/common.sh

"${cc[@]}" -S main.c -o - | substitute_dots > "$work/tails.s"
grep -q '^    TEST_DOT .*__xs_reg_v' "$work/tails.s"
run tails "$work/tails.s"

python3 ../../scripts/gen_cases.py > "$work/random_cases.h"
cp ../random/main_random.c "$work/"
"${cc[@]}" -S "$work/main_random.c" -o - | sed '/csrs[[:space:]]*mstatus/d' > "$work/random.s"
"${cc[@]}" -E -P ../random/vdot.S | substitute_dots > "$work/dots.s"
grep -q '^    TEST_DOT ' "$work/dots.s"
run random "$work/random.s" "$work/dots.s"

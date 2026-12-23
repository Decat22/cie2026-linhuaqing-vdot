#!/usr/bin/env bash
# Cross-check the model under Linux user-mode QEMU. The replacement applies
# only to temporary copies of the hand-written and inline assembly. Timing and
# custom-instruction semantics still require XiangShan + NEMU DiffTest.
set -euo pipefail
cd "$(dirname "$0")/.."
source qemu/common.sh
for kernel in vdot16_kernels dot_tree scores; do
    "${cc[@]}" -E -P "$kernel.S" | substitute_dots > "$work/$kernel.s"
    grep -q '^    TEST_DOT ' "$work/$kernel.s"
    "${cc[@]}" -c "$work/$kernel.s" -o "$work/$kernel.o"
done
run vdot16 vdot16_test.c "$work/vdot16_kernels.o"
run guard qemu/guard.c "$work/vdot16_kernels.o"
"${cc[@]}" -S qemu/tiled.c -o - | substitute_dots > "$work/tiled.s"
grep -q '^    TEST_DOT ' "$work/tiled.s"
run tiled "$work/tiled.s"
for suite in post mix; do
    run "$suite" "$suite"_test.c "$suite.S"
done
run scale -DFULL_DIVISOR_SWEEP scale_test.c scale.S
run sum_pair sum_pair_test.c post.S sum_pair.S
python3 oracle.py --prompts "$work/prompt_data.inc"
"${cc[@]}" -DMODEL_PROMPTS=1 -DRVV_QK=1 -DRMS_SUM_PAIR=1 -DUSE_VDOT16=1 \
    -S main.c -o - | substitute_dots > "$work/model.s"
run prompts "$work/model.s" "$work"/*.o scores_rvv.S post.S scale.S mix.S rvv_wide.S sum_pair.S
echo "32 initial tokens, 4 backends, 16384 logits"

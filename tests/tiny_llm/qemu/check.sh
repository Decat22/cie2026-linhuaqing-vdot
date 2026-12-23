#!/usr/bin/env bash
# Cross-check the model under Linux user-mode QEMU. The replacement applies
# only to temporary copies of the hand-written and inline assembly. Timing and
# custom-instruction semantics still require XiangShan + NEMU DiffTest.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap '/bin/rm -rf "$work"' EXIT
cc=(riscv64-unknown-elf-gcc -ffreestanding -march=rv64gcv -mabi=lp64d
    -O2 -fno-tree-vectorize -nostdlib -static -Wl,--no-relax -Iqemu -I"$work")
substitute_dots() {
    cat qemu/dot.inc
    sed -E '
        s/^[[:space:]]*\.word[[:space:]]+(.*0x0b.*)/    TEST_DOT \1/
        s/^[[:space:]]*\.insn r 0x0b, 0x0, (0x0[1357]), x([0-9]+), x([0-9]+), x([0-9]+)$/    TEST_DOT (\1<<25)|(\4<<20)|(\3<<15)|(\2<<7)|0x0b/
    '
}
for kernel in vdot16_kernels dot_tree scores; do
    "${cc[@]}" -E -P "$kernel.S" | substitute_dots > "$work/$kernel.s"
    grep -q '^    TEST_DOT ' "$work/$kernel.s"
    "${cc[@]}" -c "$work/$kernel.s" -o "$work/$kernel.o"
done
run() {
    local suite=$1
    shift
    "${cc[@]}" qemu/entry.S "$@" -o "$work/$suite"
    taskset -c 12 /usr/local/bin/qemu-riscv64 -cpu rv64,v=true,vlen=128,elen=64,vext_spec=v1.0 "$work/$suite" ||
        { echo "QEMU $suite failed ($?)" >&2; exit 1; }
    echo "QEMU $suite passed"
}
run vdot16 vdot16_test.c "$work/vdot16_kernels.o"
for suite in post scale mix; do
    run "$suite" "$suite"_test.c "$suite.S"
done
run sum_pair sum_pair_test.c post.S sum_pair.S
python3 oracle.py --prompts "$work/prompt_data.inc"
"${cc[@]}" -DMODEL_PROMPTS=1 -DRVV_QK=1 -DRMS_SUM_PAIR=1 -DUSE_VDOT16=1 \
    -S main.c -o - | substitute_dots > "$work/model.s"
run prompts "$work/model.s" "$work"/*.o scores_rvv.S post.S scale.S mix.S rvv_wide.S sum_pair.S
echo "32 initial tokens, 4 backends, 16384 logits"

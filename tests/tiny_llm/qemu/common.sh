# Shared user-mode QEMU build and execution helpers. Source from a
# standalone check script with set -euo pipefail.
qemu_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d)
trap '/bin/rm -rf "$work"' EXIT
riscv_cc=${RISCV_CC:-${CROSS_COMPILE:-riscv64-unknown-elf-}gcc}
if [[ -z "${RISCV_CC:-}${CROSS_COMPILE:-}" ]] && ! command -v "$riscv_cc" >/dev/null; then
    for candidate in riscv64-elf-gcc riscv64-linux-gnu-gcc; do
        if command -v "$candidate" >/dev/null; then riscv_cc=$candidate; break; fi
    done
fi
qemu=${QEMU_RISCV64:-qemu-riscv64}
for tool in "$riscv_cc" "$qemu"; do
    command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 1; }
done
cc=("$riscv_cc" -ffreestanding -march=rv64gcv -mabi=lp64d
    -O2 -fno-tree-vectorize -nostdlib -static -Wl,--no-relax -I"$qemu_dir" -I"$work")
substitute_dots() {
    cat "$qemu_dir/dot.inc"
    sed -E '
        s/^[[:space:]]*\.word[[:space:]]+(.*0x0(b|[26ae][0-9a-fA-F]{4}[08]b).*)/    TEST_DOT \1/
        s/^[[:space:]]*\.insn r 0x0b, 0x0, (0x0[1357]), x([0-9]+), x([0-9]+), x([0-9]+)$/    TEST_DOT (\1<<25)|(\4<<20)|(\3<<15)|(\2<<7)|0x0b/
    '
}
run() {
    local suite=$1
    shift
    "${cc[@]}" "$qemu_dir/entry.S" "$@" -o "$work/$suite"
    "$qemu" -cpu rv64,v=true,vlen=128,elen=64,vext_spec=v1.0 "$work/$suite" ||
        { echo "QEMU $suite failed ($?)" >&2; exit 1; }
    echo "QEMU $suite passed"
}

# Shared user-mode QEMU build and execution helpers. Source from a
# standalone check script with set -euo pipefail.
qemu_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d)
trap '/bin/rm -rf "$work"' EXIT
cc=(riscv64-unknown-elf-gcc -ffreestanding -march=rv64gcv -mabi=lp64d
    -O2 -fno-tree-vectorize -nostdlib -static -Wl,--no-relax -I"$qemu_dir" -I"$work")
substitute_dots() {
    cat "$qemu_dir/dot.inc"
    sed -E '
        s/^[[:space:]]*\.word[[:space:]]+(.*0x0b.*)/    TEST_DOT \1/
        s/^[[:space:]]*\.insn r 0x0b, 0x0, (0x0[1357]), x([0-9]+), x([0-9]+), x([0-9]+)$/    TEST_DOT (\1<<25)|(\4<<20)|(\3<<15)|(\2<<7)|0x0b/
    '
}
run() {
    local suite=$1
    shift
    "${cc[@]}" "$qemu_dir/entry.S" "$@" -o "$work/$suite"
    taskset -c 12 /usr/local/bin/qemu-riscv64 -cpu rv64,v=true,vlen=128,elen=64,vext_spec=v1.0 "$work/$suite" ||
        { echo "QEMU $suite failed ($?)" >&2; exit 1; }
    echo "QEMU $suite passed"
}

#!/usr/bin/env bash
# Run the seven schedules in separate AM build directories.
set -euo pipefail
out="${1:?provide a new output directory}"
mkdir "$out"
out="$(cd "$out" && pwd)"
cd "$(dirname "$0")"
: "${AM_HOME:?}" "${NOOP_HOME:?}" "${NEMU_HOME:?}"
variants=(l0s0 l0s1 l1s0 l1s1 l2s0 l2s1 eight)
for variant in "${variants[@]}"; do
    dir="$out/$variant"
    mkdir "$dir"
    cp gemv.S "$dir/"
    if [[ "$variant" == eight ]]; then
        src=tile8.S
        cp "$src" "$dir/"
        sed 's/cie_gemv_tile4/cie_gemv_tile8/g' compare.c > "$dir/compare.c"
    else
        src=tile4.S
        cp compare.c "$dir/"
        {
            echo "#define LOAD_ROWS ${variant:1:1}"
            echo "#define SEG_STORE ${variant:3:1}"
            cat "$src"
        } > "$dir/$src"
    fi
    sed "s/^SRCS = .*/SRCS = compare.c gemv.S $src/" Makefile > "$dir/Makefile"
    make -C "$dir" ARCH=riscv64-xs LINUX_GNU_TOOLCHAIN=1 MARCH=rv64gcv > "$dir/build.log" 2>&1
done
mkdir "$out/edge"
cp edge.c tile4.S "$out/edge/"
sed -e 's/^NAME = .*/NAME = gemv-edge/' -e 's/^SRCS = .*/SRCS = edge.c tile4.S/' Makefile > "$out/edge/Makefile"
make -C "$out/edge" ARCH=riscv64-xs LINUX_GNU_TOOLCHAIN=1 MARCH=rv64gcv > "$out/edge/build.log" 2>&1
pids=()
for variant in "${variants[@]}"; do
    dir="$out/$variant"
    "$NOOP_HOME/build/emu" -i "$dir/build/cie2026-vdot-gemv-riscv64-xs.bin" \
        --ram-size=256MB --no-snapshot --diff="$NEMU_HOME/build/riscv64-nemu-interpreter-so" \
        > "$dir/run.log" 2>&1 &
    pids+=("$!")
done
"$NOOP_HOME/build/emu" -i "$out/edge/build/gemv-edge-riscv64-xs.bin" \
    --ram-size=256MB --no-snapshot --diff="$NEMU_HOME/build/riscv64-nemu-interpreter-so" \
    > "$out/edge/run.log" 2>&1 &
pids+=("$!")
status=0
for pid in "${pids[@]}"; do wait "$pid" || status=1; done
grep -q 'EDGE_PASS cases=19' "$out/edge/run.log" && grep -q 'HIT GOOD TRAP' "$out/edge/run.log" || status=1
python3 summarize_sweep.py "$out" || status=1
exit "$status"

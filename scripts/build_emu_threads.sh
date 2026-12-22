#!/usr/bin/env bash
# Use a separate Verilator makefile for each partition of the same SimTop.
set -euo pipefail
: "${NOOP_HOME:?set NOOP_HOME to the patched XiangShan checkout}"
xs=$(cd "$NOOP_HOME" && pwd)
export NOOP_HOME="$xs"
jobs=${BUILD_JOBS:-4}
[[ "$jobs" =~ ^[1-9][0-9]*$ ]] || { echo "invalid BUILD_JOBS" >&2; exit 2; }
if (( $# == 0 )); then set -- 1 2; fi
for n in "$@"; do
    case "$n" in
        1|2|4) ;;
        *) echo "expected thread counts from 1, 2, 4" >&2; exit 2 ;;
    esac
done
make -C "$xs" sim-verilog
for n in "$@"; do
    threads=$n
    # The project's single-thread build omits --threads and EMU_THREAD.
    if [[ $n == 1 ]]; then threads=0; fi
    dir="$xs/build/threads-$n"
    mkdir -p "$dir"
    make -C "$xs/difftest" -j"$jobs" emu DESIGN_DIR="$xs" SIM_TOP=SimTop \
        NUM_CORES=1 RTL_SUFFIX=sv EMU_THREADS="$threads" \
        EMU_DIR="$dir/obj" EMU="$dir/emu"
    test -x "$dir/emu"
    echo "threads=$n binary=$dir/emu"
done

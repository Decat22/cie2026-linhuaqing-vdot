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
build="$xs/build"
if [[ -n "${PREBUILT_SIMTOP:-}" ]]; then
    # The extracted RTL bundle lives outside the checkout. Keep its objects
    # separate so a new partition cannot pick up a different SimTop.
    build=$(cd "$PREBUILT_SIMTOP" && pwd)
    for file in rtl-revisions.txt rtl/SimTop.sv generated-src/difftest-dpic.cpp \
                generated-src/diffstate.h chisel_db.cpp chisel_db.h constantin.cpp \
                constantin.hpp constantin.txt rtl-files.sha256 rtl-patch.sha256; do
        [[ -s "$build/$file" ]] || { echo "missing $build/$file" >&2; exit 1; }
    done
    versions="$build/rtl-revisions.txt"
    if [[ "$(head -1 "$versions")" != "$(git -C "$xs" rev-parse HEAD)" ||
          "$(awk '$2=="difftest" {print $1}' "$versions")" != "$(git -C "$xs/difftest" rev-parse HEAD)" ]]; then
        echo "SimTop bundle and checkout revisions differ" >&2
        exit 1
    fi
    patch=$(cd "$(dirname "$0")/../rtl" && pwd)/baseline_to_official8.patch
    (cd "$build" && sha256sum --quiet -c rtl-files.sha256)
    if [[ "$(cat "$build/rtl-patch.sha256")" != "$(sha256sum "$patch" | cut -d' ' -f1)" ]]; then
        echo "RTL patch checksum mismatch" >&2
        exit 1
    fi
else
    make -C "$xs" sim-verilog
fi
for n in "$@"; do
    threads=$n
    # The project's single-thread build omits --threads and EMU_THREAD.
    if [[ $n == 1 ]]; then threads=0; fi
    dir="$build/threads-$n"
    mkdir -p "$dir"
    make -C "$xs/difftest" -j"$jobs" emu DESIGN_DIR="$xs" SIM_TOP=SimTop \
        BUILD_DIR="$build" NUM_CORES=1 RTL_SUFFIX=sv EMU_THREADS="$threads" \
        EMU_DIR="$dir/obj" EMU="$dir/emu"
    test -x "$dir/emu"
    echo "threads=$n binary=$dir/emu"
done

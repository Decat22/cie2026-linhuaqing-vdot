#!/usr/bin/env bash
# Each backend gets a fresh machine with the same data, code and entry point.
set -euo pipefail
: "${AM_HOME:?}" "${NEMU_HOME:?}"
if [[ "${STANDALONE_ONLY:-0}" != 1 ]]; then : "${NOOP_HOME:?}"; fi
if [[ -n "${RTL_CACHE_DIR:-}" && "$RTL_CACHE_DIR" != /* ]]; then
    export RTL_CACHE_DIR="$PWD/$RTL_CACHE_DIR"
fi
prepare=0
if [[ "${1:-}" == --prepare ]]; then
    prepare=1
    shift
fi
out="${1:?provide a fresh output directory}"
mkdir "$out"
out=$(cd "$out" && pwd)
cd "$(dirname "$0")"
source ../../scripts/xs_runtime.sh
src="$out/tests/tiny_llm"
mkdir -p "$src" "$out/sw/include" "$out/tests/gemv"
cp Makefile main.c *.h *.S "$src/"
scalar_tile="${SCALAR_TILE:-${SCALAR_TILE4:-0}}"
if [[ -z "${SCALAR_TILE:-}" && "${SCALAR_TILE4:-0}" == 1 ]]; then scalar_tile=4; fi
if [[ "$scalar_tile" != 0 && "$scalar_tile" != 2 && "$scalar_tile" != 4 && "$scalar_tile" != 8 ]]; then
    echo "SCALAR_TILE must be 0, 2, 4, or 8" >&2
    exit 2
fi
if [[ "$scalar_tile" == 0 ]]; then : > "$src/selection.inc"; else
    printf '#define SCALAR_TILE %s\n' "$scalar_tile" > "$src/selection.inc"
fi
sum_pair=${RMS_SUM_PAIR:-1}
case "$sum_pair" in
    0|1) export RMS_SUM_PAIR="$sum_pair" ;;
    *) echo 'RMS_SUM_PAIR must be 0 or 1' >&2; exit 2 ;;
esac
rvv_qk=${RVV_QK:-1}
case "$rvv_qk" in
    0|1) export RVV_QK="$rvv_qk" ;;
    *) echo 'RVV_QK must be 0 or 1' >&2; exit 2 ;;
esac
case "${USE_VDOT16:-1}" in
    0|1) export USE_VDOT16="${USE_VDOT16:-1}" ;;
    *) echo 'USE_VDOT16 must be 0 or 1' >&2; exit 2 ;;
esac
printf 'SCALAR_TILE=%s\nRMS_SUM_PAIR=%s\nRVV_QK=%s\nUSE_VDOT16=%s\n' \
    "$scalar_tile" "$sum_pair" "$rvv_qk" "$USE_VDOT16" > "$out/build-config.txt"
backend_names=(scalar rvv vdot vdotacc)
if [[ -n "${RUN_BACKENDS:-}" ]]; then
    IFS=, read -r -a selected_backends <<< "$RUN_BACKENDS"
else
    selected_backends=("${backend_names[@]}")
fi
if [[ ${#selected_backends[@]} -eq 0 ]]; then
    echo "RUN_BACKENDS must select one or more of: ${backend_names[*]}" >&2
    exit 2
fi
for ((selected_index = 0; selected_index < ${#selected_backends[@]}; selected_index++)); do
    name="${selected_backends[$selected_index]}"
    valid=0
    for known in "${backend_names[@]}"; do [[ "$name" == "$known" ]] && valid=1; done
    repeated=0
    for ((previous_index = 0; previous_index < selected_index; previous_index++)); do
        [[ "$name" == "${selected_backends[$previous_index]}" ]] && repeated=1
    done
    if [[ $valid -eq 0 || $repeated -eq 1 ]]; then
        echo "invalid or repeated RUN_BACKENDS entry: $name" >&2
        exit 2
    fi
done
check_selected() {
    local mode="${1:-}"
    local args=()
    for name in "${selected_backends[@]}"; do args+=("$name"); done
    if [[ "$mode" == standalone ]]; then
        python3 check_model.py --standalone "$out" --backends "${args[@]}"
    elif [[ "${NO_DIFF:-0}" == 1 ]]; then
        python3 check_model.py --no-diff "$out" --backends "${args[@]}"
    else
        python3 check_model.py "$out" --backends "${args[@]}"
    fi
}
build_model() {
    xs_build "$src" Makefile MODEL_MAIN="$1" MODEL_IMAGE="$2" \
        RVV_QK="$RVV_QK" RMS_SUM_PAIR="$RMS_SUM_PAIR" USE_VDOT16="$USE_VDOT16"
}
cp ../gemv/schedule.inc "$out/tests/gemv/"
cp ../../sw/include/xs_vdot.h "$out/sw/include/"
python3 oracle.py "$src/model_data.inc"
model_main=main.c
if [[ "$scalar_tile" != 0 ]]; then
    printf '#include "selection.inc"\n#include "main.c"\n' > "$src/model.c"
    model_main=model.c
fi
build_model "$model_main" 1 > "$out/build.log" 2>&1
python3 - "$src/build/cie2026-tiny-llm-riscv64-xs.bin" "$out" <<'PY'
from pathlib import Path
import sys
image = Path(sys.argv[1]).read_bytes()
if image.count(b'XSBENCH0') != 1:
    raise SystemExit("Expected one model selector")
for i, name in enumerate(("scalar", "rvv", "vdot", "vdotacc")):
    (Path(sys.argv[2]) / (name + ".bin")).write_bytes(
        image.replace(b'XSBENCH0', f'XSBENCH{i}'.encode()))
PY
# A functional preflight keeps NEMU's instruction-based counters out of RTL logs.
runner="$NEMU_HOME/build/riscv64-nemu-interpreter"
if [[ -x "$runner" || "${CHECK_PROMPTS:-0}" == 1 || "${STANDALONE_ONLY:-0}" == 1 ]]; then
    mkdir "$out/standalone"
    for name in "${selected_backends[@]}"; do
        rc=0
        "$runner" -b "$out/$name.bin" > "$out/standalone/$name.log" 2>&1 || rc=$?
        echo "$rc" > "$out/standalone/$name.exit"
    done
    # Standalone logs live in their own directory.
    out_standalone="$out"
    out="$out/standalone"
    check_selected standalone
    out="$out_standalone"
    if [[ "${CHECK_PROMPTS:-0}" == 1 ]]; then
        cp prompts.inc "$src/"
        python3 oracle.py --prompts "$src/prompt_data.inc"
        printf '#include "selection.inc"\n#define MODEL_PROMPTS 1\n#include "main.c"\n' > "$src/prompts.c"
        build_model prompts.c 0 > "$out/prompts_build.log" 2>&1
        "$runner" -b "$src/build/cie2026-prompts-riscv64-xs.bin" > "$out/standalone/prompts.log" 2>&1
        grep -q "HIT GOOD TRAP" "$out/standalone/prompts.log"
        grep "PROMPTS_PASS 32 16384" "$out/standalone/prompts.log"
    fi
    if [[ "${STANDALONE_ONLY:-0}" == 1 ]]; then exit 0; fi
fi

# On the hybrid CPU, one supervisor owns all thread groups and verdicts.
# Keep explicit single-thread cache and no-diff experiments on their original runner.
if [[ $prepare == 1 ]] || [[ -z "${RTL_CACHE_DIR:-}" && "${NO_DIFF:-0}" != 1 && -z "${EMU_TASKSET_CPUS:-}" ]]; then
    xs_find_runtime
    if [[ -n "${EMU_T4:-}" ]]; then
        jobs=()
        for name in "${selected_backends[@]}"; do
            case "$name" in
                scalar) cycles=680000 ;;
                rvv) cycles=245000 ;;
                vdot) cycles=220000 ;;
                vdotacc) cycles=110000 ;;
            esac
            jobs+=("$name:$cycles=$out/$name.bin")
            ln -s "batch/$name.log" "$out/$name.log"
            ln -s "batch/$name.exit" "$out/$name.exit"
        done
        if [[ $prepare == 1 ]]; then
            printf '%s\n' "${jobs[@]}" > "$out/model.jobs"
            exit 0
        fi
        python3 "$XS_SCRIPTS/sim_batch.py" --e-cps 360 "$out/batch" "${jobs[@]}"
        check_selected
        exit 0
    fi
fi

if [[ $prepare == 1 ]]; then echo "--prepare requires emu_t4" >&2; exit 1; fi
pids=()
for name in "${selected_backends[@]}"; do
    (
        rc=0
        flags=(--ram-size=256MB --no-snapshot)
        emu_args=(-i "$out/$name.bin" "${flags[@]}")
        if [[ "${NO_DIFF:-0}" == 1 ]]; then
            emu_args+=(--no-diff)
        else
            emu_args+=(--diff="${NEMU_SO:-$NEMU_HOME/build/riscv64-nemu-interpreter-so}")
        fi
        emu_cmd=("$NOOP_HOME/build/emu")
        if [[ -n "${EMU_TASKSET_CPUS:-}" ]]; then
            emu_cmd=(taskset -c "$EMU_TASKSET_CPUS" "$NOOP_HOME/build/emu")
        fi
        if [[ -n "${RTL_CACHE_DIR:-}" && "${NO_DIFF:-0}" != 1 ]]; then
            python3 cached_rtl.py "$RTL_CACHE_DIR" "$out" "$name" \
                "$NOOP_HOME/build/emu" "${NEMU_SO:-$NEMU_HOME/build/riscv64-nemu-interpreter-so}" "${flags[@]}" || rc=$?
        else
            "${emu_cmd[@]}" "${emu_args[@]}" > "$out/$name.log" 2>&1 || rc=$?
        fi
        echo "$rc" > "$out/$name.exit"
        exit "$rc"
    ) &
    pids+=("$!")
done
status=0
for pid in "${pids[@]}"; do wait "$pid" || status=1; done
check_selected || status=1
exit "$status"

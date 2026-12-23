#!/usr/bin/env bash
# Core regression. RUN_KERNEL_TESTS=1 adds individual kernels.
# RUN_TINY_LLM=1 also runs the four cold-start model backends.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
: "${AM_HOME:?请先加载 xs-env 环境}"
source "$ROOT/scripts/xs_runtime.sh"
xs_find_runtime
python3 tests/stories/prepare_step.py
OUT_DIR="${XS_RESULTS:-$ROOT/tests/results/finals_run}"
mkdir -p "$OUT_DIR"
OUT_DIR=$(cd "$OUT_DIR" && pwd)
work=$(mktemp -d "$OUT_DIR/run.XXXXXXXX")
echo "EMU = $EMU"
echo "REF = $NEMU_SO"
echo "OUT = $work"

# Several targets share a build directory. Copy the image under the AM lock
# so a later clean cannot remove or replace an image waiting for a CPU slot.
names=()
jobs=()
build_suite() {
    local name=$1 cycles=$2 dir=$3 makefile=${4:-Makefile}
    echo ">>> [BUILD] $name"
    XS_IMAGE_OUT="$work/$name.bin" xs_build "$dir" "$makefile" > "$work/${name}_build.log" 2>&1 || {
        tail -30 "$work/${name}_build.log" >&2
        exit 1
    }
    names+=("$name")
    jobs+=("$name:$cycles=$work/$name.bin")
}

build_suite vdot_boundary       56000 sw/vdot
build_suite illegal_e16         43000 tests/illegal_e16
build_suite exceptions_and_spec 42000 tests/exceptions_and_spec
build_suite rvv_baseline        66000 tests/baseline
build_suite counter             40000 tests/counter
build_suite benchmark          207000 tests/benchmark
build_suite latency            113000 tests/latency
build_suite acc_chain           60000 tests/latency Makefile.acc
mkdir "$work/random"
cp tests/random/{Makefile,main_random.c,vdot.S} "$work/random/"
python3 scripts/gen_cases.py 256 20261127 > "$work/random/random_cases.h" 2> "$work/random_generate.log"
build_suite random              57000 "$work/random"
build_suite gemv               181000 tests/gemv
build_suite stories            900000 tests/stories

if [[ "${RUN_KERNEL_TESTS:-0}" == 1 ]]; then
    build_suite edge        45000 tests/gemv Makefile.edge
    build_suite tails       54000 tests/tails
    build_suite vdot16     510000 tests/tiny_llm Makefile.vdot16
    build_suite projection 108000 tests/tiny_llm Makefile.projection
    build_suite reuse       89000 tests/tiny_llm Makefile.reuse
    build_suite wide       103000 tests/tiny_llm Makefile.wide
    build_suite tree        96000 tests/tiny_llm Makefile.tree
    build_suite scale       42000 tests/tiny_llm Makefile.scale
    build_suite mix         44000 tests/tiny_llm Makefile.mix
    build_suite post        37000 tests/tiny_llm Makefile.post
    build_suite scores      45000 tests/tiny_llm Makefile.scores
    build_suite sum_pair    42000 tests/tiny_llm Makefile.sum_pair
fi

# Put the long scalar model on group 0-3 while kernel tests fill the other groups.
shared_model=0
if [[ "${RUN_TINY_LLM:-0}" == 1 && -n "${EMU_T4:-}" ]]; then
    shared_model=1
    NOOP_HOME="${NOOP_HOME:-${XIANG_SHAN_HOME:-$HOME/xs-env/XiangShan}}" \
        RUN_BACKENDS=scalar,rvv,vdot,vdotacc STANDALONE_ONLY=0 NO_DIFF=0 \
        bash tests/tiny_llm/parallel.sh --prepare "$work/model"
    ln -s ../batch "$work/model/batch"
    while IFS= read -r spec; do jobs+=("$spec"); done < "$work/model/model.jobs"
fi

status=0
if [[ -n "${EMU_T4:-}" ]]; then
    python3 scripts/sim_batch.py --e-cps 360 "$work/batch" "${jobs[@]}" || status=1
else
    mkdir "$work/batch"
    for name in "${names[@]}"; do
        xs_difftest "$name" "$work/$name.bin" "$work/batch/$name.log" || status=1
    done
fi
for name in "${names[@]}"; do
    # Publish each run's own files, including failures. Never check an earlier log.
    for kind in build run; do
        file="${name}_$kind.log"
        target="$work/$file"
        if [[ "$kind" == run ]]; then target="$work/batch/$name.log"; fi
        ln -sfn "$target" "$OUT_DIR/$file"
    done
    ln -s "batch/$name.log" "$work/${name}_run.log"
    python3 scripts/check_finals.py "$work/${name}_run.log" || status=1
done
if ((status)); then echo "DiffTest failed. See $work/batch" >&2; exit 1; fi

python3 scripts/parse_latency.py "$work/batch/latency.log" | tee "$work/STEP8A_LATENCY_SUMMARY.txt"
python3 scripts/summarize_random.py "$work/batch/random.log" 256 20261127 0 | tee "$work/STEP8B_RANDOM_SUMMARY.txt"
python3 scripts/summarize_gemv.py "$work/batch/gemv.log" | tee "$work/STEP9_GEMV_SUMMARY.txt"
python3 scripts/summarize_probes.py "$work/batch" | tee "$work/PROBES_SUMMARY.txt"
for file in "$work"/*_SUMMARY.txt; do ln -sfn "$file" "$OUT_DIR/"; done

if ((shared_model)); then
    python3 tests/tiny_llm/check_model.py "$work/model" | tee "$work/model/summary.txt"
elif [[ "${RUN_TINY_LLM:-0}" == 1 ]]; then
    NOOP_HOME="${NOOP_HOME:-${XIANG_SHAN_HOME:-$HOME/xs-env/XiangShan}}" \
        bash tests/tiny_llm/parallel.sh "$work/model"
fi
echo "ALL FINALS SUITES COMPLETED SUCCESSFULLY"
echo "Logs & summaries saved in $work"

#!/usr/bin/env bash
set -euo pipefail

export AM_HOME="${AM_HOME:-/content/xs-env/nexus-am}"
export NEMU_HOME="${NEMU_HOME:-/content/xs-env/NEMU}"
export NOOP_HOME="${NOOP_HOME:-/content/xs-env/XiangShan}"
export XIANG_SHAN_HOME="${XIANG_SHAN_HOME:-$NOOP_HOME}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

source "$ROOT/scripts/xs_runtime.sh"
xs_find_runtime
OUT="$ROOT/tests/results/finals_run"
mkdir -p "$OUT"

SUITES=(
  "vdot_boundary:sw/vdot"
  "illegal_e16:tests/illegal_e16"
  "exceptions_and_spec:tests/exceptions_and_spec"
  "rvv_baseline:tests/baseline"
  "benchmark:tests/benchmark"
  "gemv:tests/gemv"
  "latency:tests/latency"
  "counter:tests/counter"
  "acc_chain:tests/latency"
  "tails:tests/tails"
  "tiny_llm:tests/tiny_llm"
)

BINS=()
echo ">>> [1/3] Building suites..."
for pair in "${SUITES[@]}"; do
  name="${pair%%:*}"; dir="${pair##*:}"
  echo "    - build $name"
  image="$OUT/$name/$name.bin"
  mkdir -p "$OUT/$name"
  BINS+=("$image")
  makefile=Makefile
  flags=()
  case "$name" in
    acc_chain) makefile=Makefile.acc ;;
    # Use the four-backend entry that emits TINY_LLM_ALL_PASS.
    tiny_llm) flags=(MODEL_IMAGE=0 RVV_QK=1 RMS_SUM_PAIR=1 USE_VDOT16=1) ;;
  esac
  XS_IMAGE_OUT="$image" xs_build "$dir" "$makefile" "${flags[@]}" > "$OUT/${name}_build.log" 2>&1 || {
    tail -30 "$OUT/${name}_build.log" >&2
    exit 1
  }
done

echo ">>> [2/3] Launching ${#SUITES[@]} DiffTest suites in parallel..."
PIDS=()
for pair in "${SUITES[@]}"; do
  name="${pair%%:*}"; dir="${pair##*:}"
  bin="${BINS[${#PIDS[@]}]}"
  xs_difftest "$name" "$bin" "$OUT/${name}_run.log" &
  PIDS+=("$!")
done

if [ -t 1 ] && [ -f "$ROOT/scripts/sim_monitor.py" ]; then
  python3 "$ROOT/scripts/sim_monitor.py" --log-dir "$OUT" || true
fi

status=0
logs=()
for i in "${!PIDS[@]}"; do
  name="${SUITES[$i]%%:*}"
  logs+=("$OUT/${name}_run.log")
  if ! wait "${PIDS[$i]}"; then
    echo "$name emu exited with an error" >&2
    status=1
  fi
done
python3 "$ROOT/scripts/check_finals.py" "${logs[@]}" || status=1

echo ">>> [3/3] Summary:"
grep -E "HIT GOOD TRAP|HIT BAD TRAP|TOTAL_CASES|PASSED_CASES|FAILED|SPEEDUP|ABORT|cycleCnt" "${logs[@]}" || true

if (( status == 0 )) && command -v rclone >/dev/null 2>&1; then
  echo ">>> Syncing results to mydrive:CIE2026/finals_run/ ..."
  rclone copy "$OUT/" mydrive:CIE2026/finals_run/ \
    --include '*_run.log' --include '*_build.log' -P || status=1
fi
exit "$status"

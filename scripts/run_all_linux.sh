#!/usr/bin/env bash
# ============================================================
# CIE2026 Finals — One-Command Linux Verification & Benchmark Suite
#
# Prerequisites on Linux server:
#   source ~/xs-env/env.sh
#   export XIANG_SHAN_HOME="${NOOP_HOME:-$HOME/xs-env/XiangShan}"
#   (XiangShan emu and NEMU .so already built with latest patches)
#
# Usage:
#   bash scripts/run_all_linux.sh           # Run all fast/core finals suites
#   RUN_TINY_LLM=1 bash scripts/run_all_linux.sh  # Also run full 2-layer Llama Mini-LLM benchmark
# ============================================================
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export XIANG_SHAN_HOME="${XIANG_SHAN_HOME:-${NOOP_HOME:-$HOME/xs-env/XiangShan}}"
: "${AM_HOME:?请先 source xs-env/env.sh 设置 AM_HOME}"

EMU="$XIANG_SHAN_HOME/build/emu"
[ -x "$EMU" ] || { echo "ERROR: 找不到可执行仿真器 $EMU"; exit 1; }

REF=""
for c in "${NEMU_HOME:-}/build/riscv64-nemu-interpreter-so" \
         "$XIANG_SHAN_HOME/build/riscv64-nemu-interpreter-so" \
         "$XIANG_SHAN_HOME/ready-to-run/riscv64-nemu-interpreter-so"; do
    if [ -f "$c" ]; then REF="$c"; break; fi
done
[ -n "$REF" ] || { echo "ERROR: 找不到 NEMU 参考模型 riscv64-nemu-interpreter-so"; exit 1; }

OUT_DIR="$ROOT/tests/results/finals_run"
mkdir -p "$OUT_DIR"

echo "============================================================"
echo "CIE2026 Finals Full Regression & Benchmark"
echo "EMU = $EMU"
echo "REF = $REF"
echo "OUT = $OUT_DIR"
echo "============================================================"

run_am_test() {
    local name="$1"
    local dir="$2"
    local makefile="${3:-Makefile}"
    echo ">>> [BUILD] $name ($dir)"
    make -C "$dir" -f "$makefile" ARCH=riscv64-xs CROSS_COMPILE=riscv64-unknown-elf- MARCH=rv64gcv CC="riscv64-unknown-elf-gcc -ffreestanding" > "$OUT_DIR/${name}_build.log" 2>&1
    local bin
    bin="$dir/build/$(awk '$1=="NAME" {print $3; exit}' "$dir/$makefile")-riscv64-xs.bin"
    [ -f "$bin" ] || { echo "ERROR: 未找到构建镜像 $bin"; exit 1; }
    echo ">>> [DIFFTEST] $name"
    "$EMU" -i "$bin" --ram-size=256MB --no-snapshot --diff="$REF" > "$OUT_DIR/${name}_run.log" 2>&1
    grep -E "HIT GOOD TRAP|PASS|FAIL|MCAUSE|MTVAL|LLM_|SPEEDUP" "$OUT_DIR/${name}_run.log" | tail -n 12 || true
    python3 "$ROOT/scripts/check_finals.py" "$OUT_DIR/${name}_run.log"
}

run_am_test "vdot_boundary"       "sw/vdot"
run_am_test "illegal_e16"         "tests/illegal_e16"
run_am_test "exceptions_and_spec" "tests/exceptions_and_spec"
run_am_test "rvv_baseline"        "tests/baseline"
run_am_test "benchmark"           "tests/benchmark"

echo ">>> [SUITE] latency"
bash tests/latency/run_latency.sh | tee "$OUT_DIR/latency_console.log"
cp -f tests/latency/STEP8A_LATENCY_SUMMARY.txt "$OUT_DIR/"

echo ">>> [SUITE] random (256 cases, seed 20261127)"
bash tests/random/run_random.sh 256 20261127 | tee "$OUT_DIR/random_console.log"
cp -f tests/random/STEP8B_RANDOM_SUMMARY.txt "$OUT_DIR/"

echo ">>> [SUITE] edge-LLM INT8 4-Tier GEMV (16x64)"
bash tests/gemv/run_gemv.sh | tee "$OUT_DIR/gemv_console.log"
cp -f tests/gemv/STEP9_GEMV_SUMMARY.txt "$OUT_DIR/"

if [ "${RUN_KERNEL_TESTS:-0}" = "1" ]; then
    run_am_test "tails" "tests/tails"
    run_am_test "projection" "tests/tiny_llm" Makefile.projection
    run_am_test "reuse" "tests/tiny_llm" Makefile.reuse
    run_am_test "wide" "tests/tiny_llm" Makefile.wide
    run_am_test "tree" "tests/tiny_llm" Makefile.tree
    run_am_test "scale" "tests/tiny_llm" Makefile.scale
    run_am_test "mix" "tests/tiny_llm" Makefile.mix
    run_am_test "post" "tests/tiny_llm" Makefile.post
    run_am_test "scores" "tests/tiny_llm" Makefile.scores
fi

if [ "${RUN_TINY_LLM:-0}" = "1" ]; then
    echo ">>> [SUITE] 2-Layer INT8 Llama Mini-LLM Inference (tests/tiny_llm)"
    run_am_test "tiny_llm" "tests/tiny_llm"
fi

echo "============================================================"
echo "ALL FINALS SUITES COMPLETED SUCCESSFULLY"
echo "Logs & summaries saved in: $OUT_DIR"
echo "============================================================"

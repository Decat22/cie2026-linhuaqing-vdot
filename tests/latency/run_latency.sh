#!/bin/bash
# ============================================================
# CIE2026 Phase3.4 — latency measurement, one command
# ============================================================
#
# 前置条件（与 Phase2 / Phase3 其余实验相同）：
#   1. 已在打了 vdot patch 的 XiangShan 目录下，且
#        source ./env.sh            （或已 export AM_HOME / NEMU_HOME）
#   2. build/emu 已经构建好
#   3. 已 source riscv64-xs 工具链
#
# 用法：
#   cd tests/latency
#   ./run_latency.sh
#
# 输出：
#   STEP8A_LATENCY_BUILD.log     构建日志
#   STEP8A_LATENCY_RUN.log       运行日志
#   STEP8A_LATENCY_SUMMARY.txt   解析后的延迟结果
# ============================================================

set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../scripts/xs_runtime.sh"
xs_find_runtime
prefix="$HERE/STEP8A_LATENCY"
work=$(mktemp -d "${TMPDIR:-/tmp}/dcie-latency.XXXXXXXX")
xs_run_suite latency "$HERE" "$prefix" "$work"
python3 "$XS_SCRIPTS/parse_latency.py" "$work/latency_run.log" | tee "${prefix}_SUMMARY.txt"

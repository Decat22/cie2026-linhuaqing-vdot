#!/bin/bash
# ============================================================
# CIE2026 Phase3.5 — randomized functional test, one command
# ============================================================
#
# 用法：
#   cd tests/random
#   ./run_random.sh [CASE_COUNT] [SEED]
#
# 默认 256 组 / seed 20261127
#
# 前置条件同 Phase2 / Phase3：AM_HOME 已设置，build/emu 已构建，
# NEMU 已打上 cie2026_vdot_vv 参考模型 patch。
#
# 输出：
#   random_cases.h                    生成的头文件（可复现）
#   STEP8B_RANDOM_BUILD.log
#   STEP8B_RANDOM_RUN.log
#   STEP8B_RANDOM_SUMMARY.txt
# ============================================================

set -euo pipefail
COUNT="${1:-256}"
SEED="${2:-20261127}"
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../scripts/xs_runtime.sh"
xs_find_runtime
prefix="$HERE/STEP8B_RANDOM"
work=$(mktemp -d "${TMPDIR:-/tmp}/dcie-random.XXXXXXXX")
cp "$HERE"/{Makefile,main_random.c,vdot.S} "$work/"
python3 "$XS_SCRIPTS/gen_cases.py" "$COUNT" "$SEED" > "$work/random_cases.h" 2> "${prefix}_GENERATE.log"
cp "$work/random_cases.h" "$HERE/random_cases.h"
rc=0
xs_run_suite random "$work" "$prefix" "$work" || rc=$?
[[ -f "$work/random_run.log" ]] || exit 1
python3 "$XS_SCRIPTS/summarize_random.py" "$work/random_run.log" "$COUNT" "$SEED" "$rc" | tee "${prefix}_SUMMARY.txt"

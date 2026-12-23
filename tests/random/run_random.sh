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

set -u

COUNT="${1:-256}"
SEED="${2:-20261127}"

HERE="$(cd "$(dirname "$0")" && pwd)"

# ------------------------------------------------------------
# 定位香山目录：优先 XIANG_SHAN_HOME，其次几个常见位置
# ------------------------------------------------------------
detect_shan() {
    local c
    for c in "${XIANG_SHAN_HOME:-}" \
             "${SHAN:-}" \
             "$HOME/XiangShan" \
             "$HOME/xs-env/XiangShan" \
             "$HOME/xiangshan" \
             "$HOME/Desktop/XiangShan"; do
        if [ -n "$c" ] && [ -x "$c/build/emu" ]; then
            echo "$c"
            return 0
        fi
    done
    echo ""
}

SHAN="$(detect_shan)"

echo "=============================================="
echo "CASE_COUNT  = $COUNT"
echo "SEED        = $SEED"
echo "RANDOM DIR  = $HERE"
echo "SHAN        = ${SHAN:-<未找到>}"
echo "AM_HOME     = ${AM_HOME:-<unset>}"
echo "=============================================="

if [ -z "$SHAN" ]; then
    echo "ERROR: 找不到香山目录（需要存在 \$SHAN/build/emu）"
    echo
    echo "请显式指定，例如："
    echo "    XIANG_SHAN_HOME=\$HOME/XiangShan ./run_random.sh"
    exit 1
fi

if [ -z "${AM_HOME:-}" ]; then
    echo "ERROR: AM_HOME 未设置。请先 source 香山的 env.sh"
    exit 1
fi

# ------------------------------------------------------------
# 1. 生成测试向量
# ------------------------------------------------------------
echo "[1/4] generating cases ..."
python3 "$HERE/../../scripts/gen_cases.py" "$COUNT" "$SEED" \
    > "$HERE/random_cases.h" \
    2> "$HERE/STEP8B_RANDOM_GENERATE.log"

if [ ! -s "$HERE/random_cases.h" ]; then
    echo "ERROR: 生成失败"
    cat "$HERE/STEP8B_RANDOM_GENERATE.log"
    exit 1
fi
cat "$HERE/STEP8B_RANDOM_GENERATE.log"

# ------------------------------------------------------------
# 2. 构建
# ------------------------------------------------------------
echo "[2/4] building ..."
# MARCH 必须显式给：nexus-am 的 riscv64-xs.mk 默认是 rv64gc_...，
# 不含 v 扩展，汇编会报 "extension 'v' required"。
make -C "$HERE" -f Makefile \
     ARCH=riscv64-xs \
     CROSS_COMPILE=riscv64-unknown-elf- \
     MARCH=rv64gcv \
     CC="riscv64-unknown-elf-gcc -ffreestanding" \
     > "$HERE/STEP8B_RANDOM_BUILD.log" 2>&1 || { tail -30 "$HERE/STEP8B_RANDOM_BUILD.log"; exit 1; }

BIN="$HERE/build/cie2026-vdot-random-riscv64-xs.bin"
if [ ! -f "$BIN" ]; then
    echo "ERROR: 构建失败，见 STEP8B_RANDOM_BUILD.log"
    tail -30 "$HERE/STEP8B_RANDOM_BUILD.log"
    exit 1
fi
echo "      build ok"

# ------------------------------------------------------------
# 3. 运行（DiffTest 开启）
# ------------------------------------------------------------
echo "[3/4] running with difftest ..."
# NEMU 参考模型的位置随构建方式不同，逐个试。
# 注意：这版 emu 不接受 --batch。
REF=""
for c in "${NEMU_HOME:-}/build/riscv64-nemu-interpreter-so" \
         "$SHAN/build/riscv64-nemu-interpreter-so" \
         "$SHAN/ready-to-run/riscv64-nemu-interpreter-so"; do
    if [ -f "$c" ]; then REF="$c"; break; fi
done

[ -n "$REF" ] || { echo "ERROR: 找不到 NEMU 参考模型 .so"; exit 1; }
echo "      ref = $REF"

"$SHAN/build/emu" \
    -i "$BIN" \
    --diff="$REF" \
    > "$HERE/STEP8B_RANDOM_RUN.log" 2>&1
RC=$?
echo "      run exit=$RC"

# ------------------------------------------------------------
# 4. 解析
# ------------------------------------------------------------
echo "[4/4] summarizing ..."
{
    echo "===== CIE2026 PHASE3.5 RANDOM TEST SUMMARY ====="
    echo "CASE_COUNT=$COUNT"
    echo "SEED=$SEED"
    echo "EMU_EXIT=$RC"
    grep -E "^(RESULT_MISMATCH_COUNT|UPPER_NOT_CLEARED_COUNT)=" \
         "$HERE/STEP8B_RANDOM_RUN.log"
    grep -E "RANDOM_ALL_PASS|RANDOM_FAIL" "$HERE/STEP8B_RANDOM_RUN.log"
    grep -E "HIT (GOOD|BAD) TRAP" "$HERE/STEP8B_RANDOM_RUN.log"
    if grep -q "RANDOM_ALL_PASS" "$HERE/STEP8B_RANDOM_RUN.log" \
       && [ "$RC" -eq 0 ]; then
        echo "RANDOM_TEST_VERDICT=PASS"
    else
        echo "RANDOM_TEST_VERDICT=FAIL"
        echo "--- first mismatches ---"
        grep -E "MISMATCH|UPPER_NOT_CLEARED" \
             "$HERE/STEP8B_RANDOM_RUN.log" | head -20
    fi
} > "$HERE/STEP8B_RANDOM_SUMMARY.txt"

cat "$HERE/STEP8B_RANDOM_SUMMARY.txt"

# 让退出码反映判定，否则 CI/包装脚本会误判成功
if grep -q "RANDOM_TEST_VERDICT=PASS" "$HERE/STEP8B_RANDOM_SUMMARY.txt"; then
    exit 0
else
    exit 1
fi

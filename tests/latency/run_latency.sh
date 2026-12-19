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

set -u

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
echo "LATENCY DIR = $HERE"
echo "SHAN        = ${SHAN:-<未找到>}"
echo "AM_HOME     = ${AM_HOME:-<unset>}"
echo "NEMU_HOME   = ${NEMU_HOME:-<unset>}"
echo "=============================================="

if [ -z "$SHAN" ]; then
    echo "ERROR: 找不到香山目录（需要存在 \$SHAN/build/emu）"
    echo
    echo "请显式指定，例如："
    echo "    XIANG_SHAN_HOME=\$HOME/XiangShan ./run_latency.sh"
    exit 1
fi

if [ -z "${AM_HOME:-}" ]; then
    echo "ERROR: AM_HOME 未设置。请先 source 香山的 env.sh"
    exit 1
fi

# ------------------------------------------------------------
# 1. 构建
# ------------------------------------------------------------
echo "[1/3] building ..."
# MARCH 必须显式给：nexus-am 的 riscv64-xs.mk 默认是 rv64gc_...，
# 不含 v 扩展，汇编会报 "extension 'v' required"。
# LINUX_GNU_TOOLCHAIN=1 也是必须的：不传的话 nexus-am 会去找
# riscv64-unknown-linux-gnu-gcc，而这台机器上只有 riscv64-linux-gnu-gcc。
# 与 STEP6C_RVV_BASELINE_BUILD_IDENTITY.txt 记录的黄金命令一致。
make -C "$HERE" -f Makefile \
     ARCH=riscv64-xs \
     LINUX_GNU_TOOLCHAIN=1 \
     MARCH=rv64gcv \
     > "$HERE/STEP8A_LATENCY_BUILD.log" 2>&1 || { tail -30 "$HERE/STEP8A_LATENCY_BUILD.log"; exit 1; }

if [ ! -f "$HERE/build/cie2026-vdot-latency-riscv64-xs.bin" ]; then
    echo "ERROR: 构建失败，见 STEP8A_LATENCY_BUILD.log"
    tail -30 "$HERE/STEP8A_LATENCY_BUILD.log"
    exit 1
fi
echo "      build ok"

# ------------------------------------------------------------
# 2. 运行
# ------------------------------------------------------------
echo "[2/3] running ..."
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
    -i "$HERE/build/cie2026-vdot-latency-riscv64-xs.bin" \
    --diff="$REF" \
    > "$HERE/STEP8A_LATENCY_RUN.log" 2>&1
RUN_RC=$?
echo "      run exit=$RUN_RC"
grep -E "CYCLE|PER_ITER|COMPLETE|HIT (GOOD|BAD)" \
     "$HERE/STEP8A_LATENCY_RUN.log" | tail -30

if [ "$RUN_RC" -ne 0 ]; then
    echo "ERROR: emu 退出码 $RUN_RC，见 STEP8A_LATENCY_RUN.log" >&2
    exit "$RUN_RC"
fi
if ! grep -q "VDOT_LATENCY_RUN_COMPLETE" "$HERE/STEP8A_LATENCY_RUN.log"; then
    echo "ERROR: 运行未跑完（缺少 VDOT_LATENCY_RUN_COMPLETE）" >&2
    exit 1
fi

# ------------------------------------------------------------
# 3. 解析
# ------------------------------------------------------------
echo "[3/3] parsing ..."
python3 "$HERE/../../scripts/parse_latency.py" \
    "$HERE/STEP8A_LATENCY_RUN.log" \
    > "$HERE/STEP8A_LATENCY_SUMMARY.txt"
PARSE_RC=$?

cat "$HERE/STEP8A_LATENCY_SUMMARY.txt"

exit "$PARSE_RC"

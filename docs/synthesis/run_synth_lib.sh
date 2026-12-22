#!/bin/bash
# ============================================================
# CIE2026 — 工艺库级综合（µm² 面积）
# ============================================================
#
# 与 run_synth.sh 的区别：
#
#   run_synth.sh      通用门级（techmap 到 $_AND_/$_OR_/$_XOR_）
#                     -> 等效门数，不是 µm²
#   run_synth_lib.sh  映射到标准单元库（abc -liberty）
#                     -> Chip area（µm²），可直接与别的队伍对比
#
# 用法：
#   ./run_synth_lib.sh <liberty文件> [模块名...]
#
# 例：
#   ./run_synth_lib.sh ./Nangate45_typ.lib
#   ./run_synth_lib.sh ./sky130_fd_sc_hd__tt_025C_1v80.lib
#
# 输出：
#   <模块>_lib.log      完整 Yosys 日志
#   SYNTHESIS_LIB_RESULT.txt  7 变体结果（cells / area_um2 / delay_ps / fmax_mhz）
# ============================================================

set -u

if [ $# -lt 1 ]; then
    echo "用法: $0 <liberty文件> [模块名...]"
    echo
    echo "还没有 liberty 文件？见 SYNTHESIS_LIBRARY.md 的下载说明。"
    exit 1
fi

LIB="$1"
shift

if [ ! -f "$LIB" ]; then
    echo "ERROR: 找不到 liberty 文件: $LIB"
    exit 1
fi

MODS=("$@")
if [ ${#MODS[@]} -eq 0 ]; then
    MODS=(baseline_unit vdot_unit vdot_unit_pipe2 vdot_unit_csa_comb vdot_unit_csa_pipe2 vdot_acc_csa_comb vdot_acc_csa_pipe2)
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/SYNTHESIS_LIB_RESULT.txt"

: > "$OUT"

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if command -v yosys >/dev/null 2>&1; then
    YOSYS_BIN=yosys
elif command -v yowasp-yosys >/dev/null 2>&1; then
    YOSYS_BIN=yowasp-yosys
else
    echo "ERROR: PATH 里没有 yosys 或 yowasp-yosys" >&2
    exit 1
fi

for MOD in "${MODS[@]}"; do
    if [ ! -f "$HERE/$MOD.v" ]; then
        echo "SKIP: $HERE/$MOD.v 不存在"
        continue
    fi

    echo ">>> synthesizing $MOD against $(basename "$LIB") ..."

    "$YOSYS_BIN" -q -l "$HERE/${MOD}_lib.log" -s - << EOF >/dev/null 2>&1
read_verilog $HERE/$MOD.v
hierarchy -top $MOD
proc
opt
techmap
opt
dfflibmap -liberty $LIB
abc -liberty $LIB -script "+strash;&get -n;&fraig -x;&put;scorr;dc2;dretime;strash;&get -n;&dch -f;&nf;&put;stime -p"
opt_clean
flatten
stat -liberty $LIB
EOF

    AREA=$(grep -oE "Chip area for module '\\\\?$MOD':[[:space:]]*[0-9.]+" \
                "$HERE/${MOD}_lib.log" | tail -1 | grep -oE "[0-9.]+$")

    CELLS=$(sed -n "/=== $MOD ===/,\$p" "$HERE/${MOD}_lib.log" \
            | grep -E "^ +[0-9]+ +([^ ]+ +)?cells$" | head -1 | awk '{print $1}')

    # 注意：这里不能叫 PATH——那是 shell 的命令搜索路径，赋值会把 basename/tee
    # 之后全部弄坏（command not found）。
    DELAY_PS=$(grep -E "ABC: WireLoad = .*Delay =" "$HERE/${MOD}_lib.log" \
            | tail -1 | sed -E 's/.*Delay =[[:space:]]*([0-9.]+) ps.*/\1/')

    if [ -z "${AREA:-}" ]; then
        echo "    面积未取到（检查 abc -liberty 是否报错，见 ${MOD}_lib.log）"
        AREA="NA"
    fi

    if [ -z "${CELLS:-}" ]; then
        CELLS="NA"
    fi

    if [ -z "${DELAY_PS:-}" ]; then
        DELAY_PS="NA"
        FMAX_MHZ="NA"
    else
        FMAX_MHZ=$(awk -v d="$DELAY_PS" 'BEGIN { if (d+0 > 0) printf "%.1f", 1000000.0/d; else print "NA" }')
    fi

    echo "$MOD|lib=$(basename "$LIB")|cells=$CELLS|area_um2=$AREA|delay_ps=$DELAY_PS|fmax_mhz=$FMAX_MHZ" \
        | tee -a "$OUT"
done

echo
echo "结果已写入 $OUT"

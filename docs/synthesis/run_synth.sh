#!/bin/bash
# 固定流程，保证可复现：保留设计结构，不做 ABC 重组
#
# 用法：./run_synth.sh <module>
#   <module> 是 docs/synthesis/ 下的网表名，如 vdot_unit / baseline_unit
set -u

if [ -z "${1:-}" ]; then
    echo "用法: $0 <module>   例: $0 vdot_unit" >&2
    exit 2
fi

# 切到脚本所在目录，保证从仓库任意位置调用都能找到网表
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE" || exit 1

MOD=$1

if [ ! -f "${MOD}.v" ]; then
    echo "错误：找不到 ${MOD}.v（应在 $HERE）" >&2
    exit 1
fi

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if command -v yosys >/dev/null 2>&1; then
    YOSYS_BIN=yosys
elif command -v yowasp-yosys >/dev/null 2>&1; then
    YOSYS_BIN=yowasp-yosys
else
    echo "错误：PATH 里没有 yosys 或 yowasp-yosys。装法：brew install yosys 或 pip install yowasp-yosys" >&2
    exit 1
fi

# 只抑制 yosys 的 stdout，stderr 留给用户看
"$YOSYS_BIN" -q -l "${MOD}_final.log" -p "
read_verilog ${MOD}.v
hierarchy -top ${MOD}
proc
opt_expr
opt_clean
techmap
opt -fast
flatten
stat
ltp -noff
" >/dev/null

CELLS=$(sed -n '/=== '"$MOD"' ===/,$p' "${MOD}_final.log" | grep -E "^ +[0-9]+ +cells$" | head -1 | awk '{print $1}')
GATES=$(sed -n '/=== '"$MOD"' ===/,$p' "${MOD}_final.log" | awk '/^ +[0-9]+ +\$_/ {s+=$1} END {print s+0}')
# 不要叫 PATH——那是命令搜索路径
LEVELS=$(grep -oE "^ *[0-9]+:" "${MOD}_final.log" | tail -1 | tr -d ' :')

if [ -z "${CELLS:-}" ] || [ -z "${LEVELS:-}" ]; then
    echo "错误：综合没有产出 cells/path（检查 ${MOD}_final.log）" >&2
    tail -20 "${MOD}_final.log" >&2
    exit 1
fi

echo "$MOD|cells=$CELLS|gates=$GATES|path=$LEVELS"

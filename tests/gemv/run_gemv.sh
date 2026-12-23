#!/bin/bash
# ============================================================
# CIE2026 Finals — Edge LLM INT8 4-Tier GEMV Benchmark Runner
# ============================================================
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"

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
echo "GEMV DIR    = $HERE"
echo "SHAN        = ${SHAN:-<未找到>}"
echo "AM_HOME     = ${AM_HOME:-<unset>}"
echo "NEMU_HOME   = ${NEMU_HOME:-<unset>}"
echo "=============================================="

if [ -z "$SHAN" ]; then
    echo "ERROR: 找不到香山目录（需要存在 \$SHAN/build/emu）"
    exit 1
fi

if [ -z "${AM_HOME:-}" ]; then
    echo "ERROR: AM_HOME 未设置。请先 source 香山的 env.sh"
    exit 1
fi

echo "[1/3] building ..."
make -C "$HERE" -f Makefile \
     ARCH=riscv64-xs \
     CROSS_COMPILE=riscv64-unknown-elf- \
     MARCH=rv64gcv \
     CC="riscv64-unknown-elf-gcc -ffreestanding" \
     > "$HERE/STEP9_GEMV_BUILD.log" 2>&1 || { tail -30 "$HERE/STEP9_GEMV_BUILD.log"; exit 1; }

BIN="$HERE/build/cie2026-vdot-gemv-riscv64-xs.bin"
if [ ! -f "$BIN" ]; then
    echo "ERROR: 构建失败，见 STEP9_GEMV_BUILD.log"
    tail -30 "$HERE/STEP9_GEMV_BUILD.log"
    exit 1
fi
echo "      build ok"

echo "[2/3] running with difftest ..."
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
    --ram-size=256MB --no-snapshot --diff="$REF" \
    > "$HERE/STEP9_GEMV_RUN.log" 2>&1
RC=$?
echo "      run exit=$RC"
python3 - "$HERE" <<'PYTHON' || exit 1
from pathlib import Path
import sys
here = Path(sys.argv[1])
sys.path.insert(0, str(here.parents[1] / "scripts"))
from check_finals import check
check("gemv", (here / "STEP9_GEMV_RUN.log").read_text(errors="replace"))
PYTHON

echo "[3/3] summarizing ..."
python3 - "$HERE/STEP9_GEMV_RUN.log" "$RC" << 'EOF' | tee "$HERE/STEP9_GEMV_SUMMARY.txt"
import re, sys

log_path, rc = sys.argv[1], int(sys.argv[2])
text = open(log_path, errors="replace").read()

nc = [int(x) for x in re.findall(r"SAMPLE_\d+_GEMV_NAIVE_CYCLES=(\d+)", text)]
ni = [int(x) for x in re.findall(r"SAMPLE_\d+_GEMV_NAIVE_INSTRET=(\d+)", text)]
bc = [int(x) for x in re.findall(r"SAMPLE_\d+_GEMV_BASELINE_CYCLES=(\d+)", text)]
bi = [int(x) for x in re.findall(r"SAMPLE_\d+_GEMV_BASELINE_INSTRET=(\d+)", text)]
vc = [int(x) for x in re.findall(r"SAMPLE_\d+_GEMV_VDOT_CYCLES=(\d+)", text)]
vi = [int(x) for x in re.findall(r"SAMPLE_\d+_GEMV_VDOT_INSTRET=(\d+)", text)]
ac = [int(x) for x in re.findall(r"SAMPLE_\d+_GEMV_VDOTACC_CYCLES=(\d+)", text)]
ai = [int(x) for x in re.findall(r"SAMPLE_\d+_GEMV_VDOTACC_INSTRET=(\d+)", text)]
passed = ("GEMV_ALL_PASS" in text) and (rc == 0)

print("===== CIE2026 FINALS 4-TIER GEMV SUMMARY =====")
print(f"EMU_EXIT={rc}")
print(f"NAIVE_RVV_CYCLES={nc} INSTRET={ni}")
print(f"TILED_RVV_CYCLES={bc} INSTRET={bi}")
print(f"CUSTOM_VDOT_CYCLES={vc} INSTRET={vi}")
print(f"CUSTOM_VDOTACC_CYCLES={ac} INSTRET={ai}")
if vc and bc and nc:
    v_avg = sum(vc) / len(vc)
    b_avg = sum(bc) / len(bc)
    n_avg = sum(nc) / len(nc)
    print(f"VDOT_SPEEDUP_VS_TILED_RVV={b_avg / v_avg:.4f}x")
    print(f"VDOT_SPEEDUP_VS_NAIVE_RVV={n_avg / v_avg:.4f}x")
    if ac:
        a_avg = sum(ac) / len(ac)
        print(f"VDOTACC_SPEEDUP_VS_VDOT={v_avg / a_avg:.4f}x")
        print(f"VDOTACC_SPEEDUP_VS_TILED_RVV={b_avg / a_avg:.4f}x")
        print(f"VDOTACC_SPEEDUP_VS_NAIVE_RVV={n_avg / a_avg:.4f}x")
if vi and bi and ni and ai:
    vi_avg, bi_avg = sum(vi) / len(vi), sum(bi) / len(bi)
    ni_avg, ai_avg = sum(ni) / len(ni), sum(ai) / len(ai)
    print(f"VDOTACC_INST_REDUCTION_VS_TILED={bi_avg / ai_avg:.4f}x")
    print(f"VDOTACC_INST_REDUCTION_VS_NAIVE={ni_avg / ai_avg:.4f}x")
print(f"GEMV_VERDICT={'PASS' if passed else 'FAIL'}")
sys.exit(0 if passed else 1)
EOF

#!/usr/bin/env python3
"""
CIE2026 Phase3.4 — parse latency run log and derive the
single-instruction latency comparison.

输入：run_latency.sh 产生的 STEP8A_LATENCY_RUN.log
输出：标准化摘要，可直接粘进文档

本脚本用的是 **原始周期数**（SAMPLE_i_*_CHAIN_CYCLES 行），除以每次迭代的
指令条数（ITER），得到浮点 cycles/iteration。不要用 main.c 里
*_CYCLES_PER_ITER 那组值——那是整数除法（49/32=1），会把精度丢光。

派生公式（见 latency.S 顶部注释）：

    L(vadd)                 = cycles_per_iter(vadd chain)
    L(vdot)                 = cycles_per_iter(vdot chain)     - L(vadd)
    L(baseline 5-inst block)= cycles_per_iter(baseline chain) - L(vadd)

    latency_speedup = L(baseline) / L(vdot)
"""

import re
import statistics
import sys

# 每条依赖链里重复的迭代次数，必须与 latency.S 的 .rept 一致。
# main.c 打印 MEASURED_ITERATIONS_PER_SAMPLE=32，二者要保持同步。
ITER = 32.0


def grab_raw(text, key):
    """抓 SAMPLE_i_<key>=<n> 的原始整数值。

    注意 key 要带 CHAIN_CYCLES 全名，避免命中 *_CYCLES_PER_ITER 行。
    """
    return [int(m) for m in re.findall(rf"{key}=(\d+)", text)]


def main():
    if len(sys.argv) != 2:
        print("usage: parse_latency.py <run.log>", file=sys.stderr)
        return 2

    with open(sys.argv[1], "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    raw_vadd = grab_raw(text, "VADD_CHAIN_CYCLES")
    raw_vdot = grab_raw(text, "VDOT_CHAIN_CYCLES")
    raw_base = grab_raw(text, "BASELINE_CHAIN_CYCLES")

    if not (raw_vadd and raw_vdot and raw_base):
        print("PARSE_RESULT=FAIL")
        print("原因：日志中缺少 *_CHAIN_CYCLES 原始行")
        print("检查 STEP8A_LATENCY_RUN.log 是否包含 VDOT_LATENCY_RUN_COMPLETE")
        return 1

    if not (len(raw_vadd) == len(raw_vdot) == len(raw_base)):
        print("PARSE_RESULT=FAIL")
        print(f"原因：三组样本数不一致 {len(raw_vadd)}/{len(raw_vdot)}/{len(raw_base)}")
        return 1

    a = statistics.median(raw_vadd) / ITER
    b = statistics.median(raw_vdot) / ITER
    c = statistics.median(raw_base) / ITER

    l_vdot = b - a
    l_base = c - a

    print("===== CIE2026 PHASE3.4 LATENCY SUMMARY =====")
    print(f"SAMPLES={len(raw_vadd)}")
    print(f"ITERATIONS_PER_SAMPLE={int(ITER)}")
    print()
    print(f"RAW_VADD_CHAIN_CYCLES={raw_vadd}")
    print(f"RAW_VDOT_CHAIN_CYCLES={raw_vdot}")
    print(f"RAW_BASELINE_CHAIN_CYCLES={raw_base}")
    print()
    print(f"CYCLES_PER_ITER_VADD={a:.2f}")
    print(f"CYCLES_PER_ITER_VDOT={b:.2f}")
    print(f"CYCLES_PER_ITER_BASELINE={c:.2f}")
    print()
    print(f"L_VADD_CYCLES={a:.2f}")
    print(f"L_VDOT_CYCLES={l_vdot:.2f}")
    print(f"L_BASELINE_DOT_CYCLES={l_base:.2f}")
    print()

    if l_vdot > 0:
        print(f"LATENCY_SPEEDUP={l_base / l_vdot:.4f}")
    else:
        print("LATENCY_SPEEDUP=UNDEFINED (L_VDOT <= 0，说明 vdot 延迟未测出)")
        print("  可能原因：链未被真正闭合，或 vadd 与 vdot 延迟相同")
        print("  检查 latency.S 中 probe B 是否每次迭代都写 v8 并被下次 vdot 读")

    print()
    print("对照 Phase3.3（吞吐，不同维度，不可互换）：")
    print("  THROUGHPUT_SPEEDUP=4.7695")

    # 一致性检查：vdot 的 FST 实测 FU 内部延迟是 2 cycles。
    # 依赖链延迟会大于 2（含写回+旁路+发射），所以这里只做方向性提示。
    print()
    if abs(l_vdot - 2.0) < 1e-9:
        print("CROSS_CHECK=PASS  L_VDOT 与 FST 实测 2 cycles 一致")
    elif l_vdot > 2.0:
        print("CROSS_CHECK=NOTE  FST 实测 FU 内部 latency=2，"
              f"依赖链测得 {l_vdot:.2f}（差值来自写回+旁路+发射）")
    else:
        print(f"CROSS_CHECK=WARN  依赖链测得 {l_vdot:.2f} 小于 FST 的 2，需复核")
    return 0


if __name__ == "__main__":
    sys.exit(main())

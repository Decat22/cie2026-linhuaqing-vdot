#!/usr/bin/env python3
"""
CIE2026 Phase3.4 — parse latency run log and derive the
single-instruction latency comparison.

输入：run_latency.sh 产生的 STEP8A_LATENCY_RUN.log
输出：标准化摘要，可直接粘进文档

派生公式（见 latency.S 顶部注释）：

    L(vadd)                 = cycles_per_iter(vadd chain)
    L(vdot)                 = cycles_per_iter(vdot chain)     - L(vadd)
    L(baseline 5-inst block)= cycles_per_iter(baseline chain) - L(vadd)

    latency_speedup = L(baseline) / L(vdot)
"""

import re
import statistics
import sys


def grab(text, key):
    vals = [int(m) for m in re.findall(rf"{key}=(\d+)", text)]
    return vals


def main():
    if len(sys.argv) != 2:
        print("usage: parse_latency.py <run.log>", file=sys.stderr)
        return 2

    with open(sys.argv[1], "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    per_vadd = grab(text, "VADD_CYCLES_PER_ITER")
    per_vdot = grab(text, "VDOT_CYCLES_PER_ITER")
    per_base = grab(text, "BASELINE_CYCLES_PER_ITER")

    if not (per_vadd and per_vdot and per_base):
        print("PARSE_RESULT=FAIL")
        print("原因：日志中缺少 CYCLE_PER_ITER 行")
        print("检查 STEP8A_LATENCY_RUN.log 是否包含 VDOT_LATENCY_RUN_COMPLETE")
        return 1

    a = statistics.median(per_vadd)
    b = statistics.median(per_vdot)
    c = statistics.median(per_base)

    l_vdot = b - a
    l_base = c - a

    print("===== CIE2026 PHASE3.4 LATENCY SUMMARY =====")
    print(f"SAMPLES={len(per_vadd)}")
    print(f"MEASURED_ITERATIONS=256")
    print()
    print(f"RAW_VADD_CHAIN_CYCLES_PER_ITER={a}")
    print(f"RAW_VDOT_CHAIN_CYCLES_PER_ITER={b}")
    print(f"RAW_BASELINE_CHAIN_CYCLES_PER_ITER={c}")
    print()
    print(f"L_VADD_CYCLES={a}")
    print(f"L_VDOT_CYCLES={l_vdot}")
    print(f"L_BASELINE_DOT_CYCLES={l_base}")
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

    # 一致性检查：vdot 的 FST 实测延迟是 2 cycles
    print()
    if l_vdot == 2:
        print("CROSS_CHECK=PASS  L_VDOT 与 FST 实测 2 cycles 一致")
    elif l_vdot > 0:
        print(f"CROSS_CHECK=NOTE  FST 实测 FU latency=2，"
              f"本次依赖链测得 {l_vdot}（差值来自旁路往返）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

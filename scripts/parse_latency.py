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


def samples(text, *, require_acc=False):
    """Read legacy chains and the optional full-width dot and accumulator probes."""
    probes = ["VADD", "VDOT", "BASELINE"]
    if "VDOT16_CHAIN_CYCLES" in text:
        probes.append("VDOT16")
    if require_acc or "ACC_CHAIN_CYCLES" in text:
        probes.extend(("VDOTACC", "VDOT16ACC"))
    if (re.findall(r"^SAMPLES=(\d+)$", text, re.M) != ["3"] or
            re.findall(r"^MEASURED_ITERATIONS_PER_SAMPLE=(\d+)$", text, re.M) != [str(int(ITER))]):
        raise ValueError("unexpected sample or iteration count")
    result = {}
    for probe in probes:
        pairs = re.findall(rf"^SAMPLE_(\d+)_{probe}_CHAIN_CYCLES=(\d+)$", text, re.M)
        if [i for i, _ in pairs] != ["0", "1", "2"] or any(int(n) < 1 for _, n in pairs):
            raise ValueError(f"missing, duplicate or invalid {probe} chain")
        result[probe] = [int(n) for _, n in pairs]
    return result


def main():
    if len(sys.argv) != 2:
        print("usage: parse_latency.py <run.log>", file=sys.stderr)
        return 2

    with open(sys.argv[1], "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    try:
        raw = samples(text)
    except ValueError as error:
        print("PARSE_RESULT=FAIL")
        print(error)
        return 1
    raw_vadd, raw_vdot, raw_base = raw["VADD"], raw["VDOT"], raw["BASELINE"]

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
    # The self-accumulating chains have no vadd in the timed interval.
    for key in ("VDOTACC", "VDOT16ACC"):
        if key in raw:
            print(f"RAW_{key}_CHAIN_CYCLES={raw[key]}")
            print(f"L_{key}_CYCLES={statistics.median(raw[key])/ITER:.2f}")
    if "VDOT16" in raw:
        print(f"RAW_VDOT16_CHAIN_CYCLES={raw['VDOT16']}")
        print(f"L_VDOT16_CYCLES={statistics.median(raw['VDOT16'])/ITER - a:.2f}")
    print()

    if l_vdot > 0:
        print(f"LATENCY_SPEEDUP={l_base / l_vdot:.4f}")
    else:
        print("LATENCY_SPEEDUP=UNDEFINED (L_VDOT <= 0，说明 vdot 延迟未测出)")
        print("  可能原因：链未被真正闭合，或 vadd 与 vdot 延迟相同")
        print("  检查 latency.S 中 probe B 是否每次迭代都写 v8 并被下次 vdot 读")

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

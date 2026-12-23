#!/usr/bin/env python3
"""Render the VDot datapath, synthesis trade-offs and measured Tiny-LLM cycles."""
import argparse
from html import escape
import math
from pathlib import Path
import re
import sys

from check_finals import check
from gen_vdot_ablation import VARIANTS, generate_module
from vdot_formal import DUT, SYN

ROOT = SYN.parents[1]
MODEL = ROOT / "tests/tiny_llm"
BACKENDS = ("scalar", "rvv", "vdot", "vdotacc")
DEFAULT_LOGS = ROOT / "tests/results/model/baseline"


def synthesis(path):
    if path.is_dir():
        path = path / "SYNTHESIS_LIB_RESULT.txt"
    data = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, *fields = line.split("|")
        values = dict(f.split("=", 1) for f in fields)
        if name in data or not {"area_um2", "delay_ps"} <= values.keys():
            raise ValueError(f"invalid or duplicate synthesis entry for {name}")
        row = float(values["area_um2"]), float(values["delay_ps"])
        if not all(math.isfinite(x) and x > 0 for x in row):
            raise ValueError(f"invalid area/delay for {name}")
        data[name] = row
    if DUT not in data:
        raise ValueError(f"no synthesis data for {DUT}")
    return data


def cycles(path):
    if path.is_file():
        text = path.read_text(errors="replace")
        check("tiny_llm", text)
        results = {}
        for name in BACKENDS:
            values = re.findall(rf"^LLM_{name.upper()}_CYCLES=(\d+)$", text, re.M)
            if len(values) != 1 or int(values[0]) <= 0:
                raise ValueError(f"missing or invalid {name} cycle count")
            results[name] = int(values[0])
        return results

    sys.path.insert(0, str(MODEL))
    try:
        from check_model import validate
        from oracle import generate, weights
    finally:
        sys.path.pop(0)
    expected = " ".join(str(tok) for tok, _ in generate(weights()))
    results = {}
    for i, name in enumerate(BACKENDS):
        log = path / f"{name}.log"
        if not log.exists():
            continue
        rc = log.with_suffix(".exit")
        # Direct simulator output need not have an accompanying exit file.
        code = rc.read_text().strip() if rc.exists() else "0"
        results[name] = validate(log.read_text(errors="replace"), code, i, expected)[0]
    if not {"rvv", "vdotacc"} <= results.keys():
        raise ValueError("expected rvv.log and vdotacc.log in the same run directory")
    return results


def datapath(data, rtl):
    code, stats = generate_module(module_name=DUT, **dict(VARIANTS)[DUT])
    if code != rtl.read_text():
        raise ValueError(f"regenerate {rtl.name} before drawing the datapath")
    area, delay = data[DUT]
    bus, ffs = stats["s1_bus_w"], stats["ffs"]
    width, high, split = stats["cpa_width"], stats["acc_hi_w"], stats["split_col"]
    start = split - width
    schedule = " → ".join(map(str, stats["s0_sched"]))
    reference = "面积和时序取自同一组标准单元映射"
    if "vdot_acc_csa_pipe2" in data:
        old_area, old_delay = data["vdot_acc_csa_pipe2"]
        reference = (f"8 项累加版 vdot_acc_csa_pipe2 · {old_area:,.2f} µm² · {old_delay:,.2f} ps"
                     f"　面积变化 {area/old_area-1:+.1%}　关键路径变化 {delay/old_delay-1:+.1%}")
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 620" width="1120" height="620" font-family="PingFang SC, Helvetica Neue, Arial, sans-serif">
  <defs>
    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"/>
    </marker>
    <marker id="arrow-blue" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#1d4ed8"/>
    </marker>
    <filter id="shadow" x="-2%" y="-2%" width="104%" height="104%">
      <feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0f172a" flood-opacity="0.08"/>
    </filter>
  </defs>

  <rect width="1120" height="620" fill="#f8fafc" rx="12"/>
  <text x="560" y="34" text-anchor="middle" font-size="20" font-weight="700" fill="#0f172a">香山昆明湖 V2 VIMacU 融合点积微架构（vdot16_acc_csa_pipe2 · 2-Stage CertainLatency(2)）</text>
  <text x="560" y="56" text-anchor="middle" font-size="12.5" fill="#475569">统一支持 vdot.vv (8-term) / vdotacc.vv (8-term+acc) / vdot16.vv (16-term) / vdot16acc.vv (16-term+acc) · {ffs} FFs · NanGate45 {delay:,.2f} ps</text>

  <!-- Stage 0 Container -->
  <rect x="210" y="80" width="380" height="440" rx="10" fill="#eff6ff" stroke="#93c5fd" stroke-width="1.8" stroke-dasharray="6,4"/>
  <text x="400" y="102" text-anchor="middle" font-size="14" font-weight="700" fill="#1e40af">Stage 0 (执行第 1 拍 · 组合压缩至高度 ≤ 4)</text>

  <!-- Stage 1 Container -->
  <rect x="650" y="80" width="430" height="440" rx="10" fill="#f0fdf4" stroke="#86efac" stroke-width="1.8" stroke-dasharray="6,4"/>
  <text x="865" y="102" text-anchor="middle" font-size="14" font-weight="700" fill="#166534">Stage 1 (执行第 2 拍 · 分段 {width}b CPA + {high}b 进位选择)</text>

  <!-- Inputs -->
  <g filter="url(#shadow)">
    <rect x="28" y="120" width="150" height="68" rx="8" fill="#ffffff" stroke="#64748b" stroke-width="1.5"/>
    <text x="103" y="144" text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">vs1[127:0] (16×INT8)</text>
    <text x="103" y="164" text-anchor="middle" font-size="11.5" fill="#475569">vs2[127:0] (16×INT8)</text>
    <text x="103" y="180" text-anchor="middle" font-size="10.5" fill="#1d4ed8">双向操作数隔离门控</text>

    <rect x="28" y="218" width="150" height="58" rx="8" fill="#ffffff" stroke="#64748b" stroke-width="1.5"/>
    <text x="103" y="242" text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">old_vd[31:0]</text>
    <text x="103" y="262" text-anchor="middle" font-size="11" fill="#475569">仅 vdot*acc 使能注入</text>

    <rect x="28" y="425" width="150" height="75" rx="8" fill="#fef2f2" stroke="#f87171" stroke-width="1.5"/>
    <text x="103" y="448" text-anchor="middle" font-size="12.5" font-weight="700" fill="#991b1b">标准 RVV 通路</text>
    <text x="103" y="467" text-anchor="middle" font-size="11" fill="#7f1d1d">2×VIMac64b + Mgu</text>
    <text x="103" y="485" text-anchor="middle" font-size="10.5" fill="#b91c1c">!inIsVDot 双向隔离</text>
  </g>

  <!-- Stage 0 Blocks -->
  <g filter="url(#shadow)">
    <rect x="232" y="120" width="336" height="78" rx="8" fill="#ffffff" stroke="#2563eb" stroke-width="1.6"/>
    <text x="400" y="144" text-anchor="middle" font-size="13.5" font-weight="700" fill="#1e3a8a">16× 8×8 Baugh-Wooley 部分积阵列</text>
    <text x="400" y="164" text-anchor="middle" font-size="11.5" fill="#334155">通道 0–7 由 inIsVDot 使能，通道 8–15 由 inIsVDot16 使能</text>
    <text x="400" y="183" text-anchor="middle" font-size="11" fill="#1d4ed8">共享全局偏置 0xFFF81000（8/16 路无需切换 Mux）</text>

    <rect x="232" y="218" width="336" height="48" rx="8" fill="#ffffff" stroke="#2563eb" stroke-width="1.4"/>
    <text x="400" y="240" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1e3a8a">old_vd[19:0] 直接注入列 0..19 + 偏置 bit 12,19</text>
    <text x="400" y="257" text-anchor="middle" font-size="11" fill="#475569">old_vd[31:20] (12-bit) 旁路直通至流水寄存器</text>

    <rect x="232" y="286" width="336" height="106" rx="8" fill="#dbeafe" stroke="#1d4ed8" stroke-width="1.8"/>
    <text x="400" y="312" text-anchor="middle" font-size="14" font-weight="700" fill="#1e3a8a">Dadda 进位保留树 · 列高 {stats["cut_target"]}</text>
    <text x="400" y="334" text-anchor="middle" font-size="12" fill="#1e293b">{schedule}</text>
    <text x="400" y="354" text-anchor="middle" font-size="11.5" fill="#334155">{stats["s0_fa"]} FA + {stats["s0_ha"]} HA · 低 {start} 列各保留 1 bit</text>
    <text x="400" y="374" text-anchor="middle" font-size="11.5" font-weight="600" fill="#1d4ed8">输出压缩至 {bus} bits 进位保留向量（列 0..19）</text>
  </g>

  <!-- Pipeline Registers (S0 -> S1) -->
  <g filter="url(#shadow)">
    <rect x="602" y="135" width="36" height="290" rx="6" fill="#f59e0b" stroke="#b45309" stroke-width="1.8"/>
    <text x="620" y="280" text-anchor="middle" font-size="12.5" font-weight="700" fill="#ffffff" transform="rotate(-90 620 280)">RegEnable (inIsVDot) · {bus}+{high}+1 = {ffs-32} FFs</text>
  </g>

  <!-- Stage 1 Blocks -->
  <g filter="url(#shadow)">
    <rect x="670" y="120" width="230" height="72" rx="8" fill="#ffffff" stroke="#16a34a" stroke-width="1.6"/>
    <text x="785" y="144" text-anchor="middle" font-size="13" font-weight="700" fill="#14532d">Stage 1 Dadda CSA (3 → 2)</text>
    <text x="785" y="164" text-anchor="middle" font-size="11.5" fill="#334155">{len(stats["s1_sched"])} 步压缩 · {stats["s1_fa"]} FA + {stats["s1_ha"]} HA</text>
    <text x="785" y="182" text-anchor="middle" font-size="11" fill="#15803d">产出列 {start}..{split-1} 双行 + c_csa (col 20)</text>

    <rect x="670" y="212" width="230" height="74" rx="8" fill="#dcfce7" stroke="#15803d" stroke-width="1.8"/>
    <text x="785" y="236" text-anchor="middle" font-size="13.5" font-weight="700" fill="#14532d">{width}-bit Sklansky 并行前缀 CPA</text>
    <text x="785" y="256" text-anchor="middle" font-size="11.5" fill="#1e293b">列 {start}..{split-1} 求和 ({(width-1).bit_length()} 级前缀)</text>
    <text x="785" y="274" text-anchor="middle" font-size="11" fill="#15803d">产出 sum[{split-1}:{start}] 与进位 c_cpa</text>

    <rect x="670" y="306" width="230" height="86" rx="8" fill="#ffffff" stroke="#16a34a" stroke-width="1.6"/>
    <text x="785" y="330" text-anchor="middle" font-size="13" font-weight="700" fill="#14532d">12-bit {{-1, 0, +1}} 并行进位选择</text>
    <text x="785" y="350" text-anchor="middle" font-size="11.5" fill="#334155">预计算 acc_hi - 1 与 acc_hi + 1</text>
    <text x="785" y="368" text-anchor="middle" font-size="11.5" fill="#334155">c_csa 预选高位候选值</text>
    <text x="785" y="384" text-anchor="middle" font-size="10.5" fill="#15803d">c_cpa 仅经过一级 MUX2</text>

    <rect x="926" y="212" width="134" height="106" rx="8" fill="#fef3c7" stroke="#d97706" stroke-width="1.8"/>
    <text x="993" y="242" text-anchor="middle" font-size="13" font-weight="700" fill="#92400e">sum32_s2</text>
    <text x="993" y="262" text-anchor="middle" font-size="11.5" fill="#78350f">32 FFs</text>
    <text x="993" y="280" text-anchor="middle" font-size="11" fill="#78350f">(RegEnable:</text>
    <text x="993" y="296" text-anchor="middle" font-size="11" fill="#78350f">s1IsVDot)</text>

    <rect x="926" y="425" width="134" height="75" rx="8" fill="#ffffff" stroke="#475569" stroke-width="1.6"/>
    <text x="993" y="450" text-anchor="middle" font-size="12.5" font-weight="700" fill="#0f172a">写回仲裁 Mux</text>
    <text x="993" y="469" text-anchor="middle" font-size="11" fill="#334155">vd[127:32] = 0</text>
    <text x="993" y="486" text-anchor="middle" font-size="11" fill="#1d4ed8">vd[31:0] = sum32</text>
  </g>

  <!-- Arrows -->
  <line x1="178" y1="154" x2="230" y2="154" stroke="#1d4ed8" stroke-width="2" marker-end="url(#arrow-blue)"/>
  <line x1="178" y1="242" x2="230" y2="242" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="400" y1="198" x2="400" y2="216" stroke="#1d4ed8" stroke-width="2" marker-end="url(#arrow-blue)"/>
  <line x1="400" y1="266" x2="400" y2="284" stroke="#334155" stroke-width="1.8" marker-end="url(#arrow)"/>
  <line x1="568" y1="339" x2="600" y2="339" stroke="#1d4ed8" stroke-width="2" marker-end="url(#arrow-blue)"/>
  <line x1="568" y1="242" x2="600" y2="242" stroke="#334155" stroke-width="1.8" marker-end="url(#arrow)"/>
  <line x1="638" y1="156" x2="668" y2="156" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="638" y1="350" x2="668" y2="350" stroke="#334155" stroke-width="1.8" marker-end="url(#arrow)"/>
  <line x1="785" y1="192" x2="785" y2="210" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="785" y1="286" x2="785" y2="304" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="900" y1="265" x2="924" y2="265" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <path d="M900 350 H914 V302 H924" fill="none" stroke="#334155" stroke-width="1.8" marker-end="url(#arrow)"/>
  <line x1="993" y1="318" x2="993" y2="423" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="178" y1="462" x2="924" y2="462" stroke="#991b1b" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#arrow)"/>

  <!-- Footer Summary -->
  <rect x="28" y="538" width="1052" height="62" rx="8" fill="#0f172a"/>
  <text x="554" y="563" text-anchor="middle" font-size="13" font-weight="700" fill="#f8fafc">NanGate45 综合估算 · {DUT} · {area:,.2f} µm² · RTL {ffs} FFs · {delay:,.2f} ps ({1e6/delay:,.1f} MHz)</text>
  <text x="554" y="585" text-anchor="middle" font-size="12" fill="#94a3b8">{reference}</text>
</svg>
"""
    return svg


def label(x, y, text, *, anchor="start", size=13, weight=400, color="#334155"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" '
            f'font-weight="{weight}" fill="{color}">{escape(str(text))}</text>')


def chart(title, subtitle, height):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="{height}" '
        f'viewBox="0 0 1120 {height}" font-family="PingFang SC, Helvetica Neue, Arial, sans-serif">',
        '<rect width="100%" height="100%" rx="14" fill="#f8fafc"/>',
        label(38, 42, title, size=22, weight=700, color="#0f172a"),
        label(38, 68, subtitle, color="#475569"),
    ]


def pareto(data):
    rows = sorted(data.items(), key=lambda entry: entry[1])
    h = max(505, 167 + 33 * len(rows))
    svg = chart("点积单元的面积与关键路径", "NanGate45 · Yosys / ABC 标准单元映射 · 虚线连接帕累托前沿", h)
    x0, x1, y0, y1 = 102, 615, 115, h - 66

    def axis(values, lo, hi):
        span = max(max(values) - min(values), max(values) * .1)
        a, b = min(values) - .07 * span, max(values) + .07 * span
        return lambda v: lo + (v-a) / (b-a) * (hi-lo), [a + (b-a)*i/5 for i in range(6)]

    x, xs = axis([a for _, (a, _) in rows], x0, x1)
    y, ys = axis([d for _, (_, d) in rows], y1, y0)
    for v in xs:
        svg.append(f'<path d="M{x(v):.1f},{y0}V{y1}" stroke="#dbe3ec"/>')
        svg.append(label(x(v), y1+19, f"{v:,.0f}", size=12, anchor="middle"))
    for v in ys:
        svg.append(f'<path d="M{x0},{y(v):.1f}H{x1}" stroke="#dbe3ec"/>')
        svg.append(label(x0-11, y(v)+4, f"{v:,.0f}", size=12, anchor="end"))
    svg.extend([label(x0, y0-14, "延迟（ps）", weight=600),
                label((x0+x1)/2, h-18, "面积（µm²）", anchor="middle", weight=600)])
    frontier = []
    best = math.inf
    for _, (a, d) in rows:
        if d < best:
            frontier.append(f"{x(a):.1f},{y(d):.1f}")
            best = d
    svg.append(f'<polyline points="{" ".join(frontier)}" fill="none" stroke="#0d9488" '
               'stroke-width="2" stroke-dasharray="5 4"/>')
    svg.extend([label(688, 114, "模块", weight=600), label(989, 114, "µm²", anchor="end", weight=600),
                label(1083, 114, "ps", anchor="end", weight=600)])
    for i, (name, (a, d)) in enumerate(rows, 1):
        col = "#047857" if name == DUT else "#2856a1" if "pipe" in name else "#52657b"
        yy = 114 + 33 * i
        svg.append(f'<circle cx="{x(a):.1f}" cy="{y(d):.1f}" r="6" fill="{col}" stroke="white"/>')
        svg.append(label(x(a)+9, y(d)+4, i, weight=700, size=11, color=col))
        svg.extend([label(670, yy, i, anchor="end", color=col, weight=600),
                    label(688, yy, name, color=col, weight=700 if name == DUT else 400),
                    label(989, yy, f"{a:,.2f}", anchor="end"),
                    label(1083, yy, f"{d:,.2f}", anchor="end")])
    return "\n".join(svg + ["</svg>\n"])


def performance(results, path):
    h = 146 + 64 * len(results)
    source = path.name or path.resolve().name
    subtitle = f"日志 {source} · 四个生成词元 · 加速比以 RVV 为基准"
    names = {"rvv": "RVV", "vdot": "VDOT", "vdotacc": "VDOTACC", "scalar": "标量"}
    svg = chart("Tiny-LLM 推理周期", subtitle, h)
    svg.extend([label(963, 107, "周期", anchor="end", weight=600),
                label(1070, 107, "加速比", anchor="end", weight=600)])
    for i, (name, value) in enumerate(results.items()):
        y = 142 + 64 * i
        width = 635 * value / max(results.values())
        col = {"vdotacc": "#047857", "vdot": "#2563eb", "rvv": "#475569"}.get(name, "#8494aa")
        svg.extend([label(40, y+5, names[name], weight=600),
                    f'<rect x="178" y="{y-15}" width="635" height="30" rx="5" fill="#e2e8f0"/>',
                    f'<rect x="178" y="{y-15}" width="{width:.2f}" height="30" rx="5" fill="{col}"/>',
                    label(963, y+5, f"{value:,}", anchor="end", weight=600, size=16),
                    label(1070, y+5, f"{results['rvv']/value:.2f}×", anchor="end", weight=600, size=16)])
    return "\n".join(svg + ["</svg>\n"])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--synth", "--synth-file", "--synth-dir", type=Path, default=SYN,
                   help="SYNTHESIS_LIB_RESULT.txt or its directory")
    p.add_argument("--log-dir", "--perf-log", "--model-dir", type=Path, default=DEFAULT_LOGS,
                   help="Tiny-LLM backend logs or a serial benchmark log")
    p.add_argument("--rtl", type=Path, default=SYN / f"{DUT}.v")
    p.add_argument("--out-dir", "--out", type=Path, default=ROOT / "docs/figures")
    args = p.parse_args(argv)
    data, results = synthesis(args.synth), cycles(args.log_dir)
    figures = {
        "vimacu_vdot16_datapath.svg": datapath(data, args.rtl),
        "ppa_pareto_nangate45.svg": pareto(data),
        "perf_comparison.svg": performance(results, args.log_dir),
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, svg in figures.items():
        (args.out_dir / name).write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()

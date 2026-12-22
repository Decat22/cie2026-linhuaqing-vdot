#!/usr/bin/env python3
"""
Generate publication-quality SVG architecture & PPA figures for DCIE2026 final report and slides.
Zero external dependencies (pure Python stdlib).
"""

from pathlib import Path
import html

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "figures"


def write_datapath_svg():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 620" width="1120" height="620" font-family="PingFang SC, Helvetica Neue, Arial, sans-serif">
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
  <text x="560" y="56" text-anchor="middle" font-size="12.5" fill="#475569">统一支持 vdot.vv (8-term) / vdotacc.vv (8-term+acc) / vdot16.vv (16-term) / vdot16acc.vv (16-term+acc) · 112 FFs · NanGate45 1,080.44 ps</text>

  <!-- Stage 0 Container -->
  <rect x="210" y="80" width="380" height="440" rx="10" fill="#eff6ff" stroke="#93c5fd" stroke-width="1.8" stroke-dasharray="6,4"/>
  <text x="400" y="102" text-anchor="middle" font-size="14" font-weight="700" fill="#1e40af">Stage 0 (执行第 1 拍 · 组合压缩至高度 ≤ 4)</text>

  <!-- Stage 1 Container -->
  <rect x="650" y="80" width="430" height="440" rx="10" fill="#f0fdf4" stroke="#86efac" stroke-width="1.8" stroke-dasharray="6,4"/>
  <text x="865" y="102" text-anchor="middle" font-size="14" font-weight="700" fill="#166534">Stage 1 (执行第 2 拍 · 分段 17b CPA + 12b 进位选择)</text>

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
    <text x="400" y="164" text-anchor="middle" font-size="11.5" fill="#334155">m=0..7: inIsVDot 门控 | m=8..15: inIsVDot &amp;&amp; inIsVDot16</text>
    <text x="400" y="183" text-anchor="middle" font-size="11" fill="#1d4ed8">共享全局偏置 0xFFF81000（8/16 路无需切换 Mux）</text>

    <rect x="232" y="218" width="336" height="48" rx="8" fill="#ffffff" stroke="#2563eb" stroke-width="1.4"/>
    <text x="400" y="240" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1e3a8a">old_vd[19:0] 直接注入列 0..19 + 偏置 bit 12,19</text>
    <text x="400" y="257" text-anchor="middle" font-size="11" fill="#475569">old_vd[31:20] (12-bit) 旁路直通至流水寄存器</text>

    <rect x="232" y="286" width="336" height="106" rx="8" fill="#dbeafe" stroke="#1d4ed8" stroke-width="1.8"/>
    <text x="400" y="312" text-anchor="middle" font-size="14" font-weight="700" fill="#1e3a8a">TDM 延时平衡 Dadda 进位保留树 (Cut@4)</text>
    <text x="400" y="334" text-anchor="middle" font-size="12" fill="#1e293b">9 步压缩序列: 94 → 63 → 42 → 28 → 19 → 13 → 9 → 6 → 4</text>
    <text x="400" y="354" text-anchor="middle" font-size="11.5" fill="#334155">Stage 0 实例化: 979 FA + 23 HA（列 0..2 已压至 1 bit）</text>
    <text x="400" y="374" text-anchor="middle" font-size="11.5" font-weight="600" fill="#1d4ed8">输出压缩至 67 bits 进位保留向量（列 0..19）</text>
  </g>

  <!-- Pipeline Registers (S0 -> S1) -->
  <g filter="url(#shadow)">
    <rect x="602" y="135" width="36" height="290" rx="6" fill="#f59e0b" stroke="#b45309" stroke-width="1.8"/>
    <text x="620" y="280" text-anchor="middle" font-size="12.5" font-weight="700" fill="#ffffff" transform="rotate(-90 620 280)">RegEnable (inIsVDot) · 67+12+1 = 80 FFs</text>
  </g>

  <!-- Stage 1 Blocks -->
  <g filter="url(#shadow)">
    <rect x="670" y="120" width="230" height="72" rx="8" fill="#ffffff" stroke="#16a34a" stroke-width="1.6"/>
    <text x="785" y="144" text-anchor="middle" font-size="13" font-weight="700" fill="#14532d">Stage 1 Dadda CSA (3 → 2)</text>
    <text x="785" y="164" text-anchor="middle" font-size="11.5" fill="#334155">仅 2 步压缩 (29 FA + 3 HA)</text>
    <text x="785" y="182" text-anchor="middle" font-size="11" fill="#15803d">产出列 3..19 双行 + c_csa (col 20)</text>

    <rect x="670" y="212" width="230" height="74" rx="8" fill="#dcfce7" stroke="#15803d" stroke-width="1.8"/>
    <text x="785" y="236" text-anchor="middle" font-size="13.5" font-weight="700" fill="#14532d">17-bit Sklansky 并行前缀 CPA</text>
    <text x="785" y="256" text-anchor="middle" font-size="11.5" fill="#1e293b">列 3..19 求和 (5 级前缀)</text>
    <text x="785" y="274" text-anchor="middle" font-size="11" fill="#15803d">产出 sum[19:3] 与进位 c_cpa</text>

    <rect x="670" y="306" width="230" height="86" rx="8" fill="#ffffff" stroke="#16a34a" stroke-width="1.6"/>
    <text x="785" y="330" text-anchor="middle" font-size="13" font-weight="700" fill="#14532d">12-bit {-1, 0, +1} 并行进位选择</text>
    <text x="785" y="350" text-anchor="middle" font-size="11.5" fill="#334155">预计算 acc_hi - 1 与 acc_hi + 1</text>
    <text x="785" y="368" text-anchor="middle" font-size="11.5" fill="#334155">由 (c_csa, c_cpa) 1 级 Mux 选通</text>
    <text x="785" y="384" text-anchor="middle" font-size="10.5" fill="#15803d">消除高 12 列 HA 涟漪与 29b 扇出脊柱</text>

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
  <line x1="400" y1="198" x2="400" y2="284" stroke="#1d4ed8" stroke-width="2" marker-end="url(#arrow-blue)"/>
  <line x1="400" y1="266" x2="400" y2="284" stroke="#334155" stroke-width="1.8"/>
  <line x1="568" y1="339" x2="600" y2="339" stroke="#1d4ed8" stroke-width="2" marker-end="url(#arrow-blue)"/>
  <line x1="568" y1="242" x2="600" y2="242" stroke="#334155" stroke-width="1.8" marker-end="url(#arrow)"/>
  <line x1="638" y1="156" x2="668" y2="156" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="638" y1="350" x2="668" y2="350" stroke="#334155" stroke-width="1.8" marker-end="url(#arrow)"/>
  <line x1="785" y1="192" x2="785" y2="210" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="785" y1="286" x2="785" y2="304" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="900" y1="265" x2="924" y2="265" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="993" y1="318" x2="993" y2="423" stroke="#334155" stroke-width="2" marker-end="url(#arrow)"/>
  <line x1="178" y1="462" x2="924" y2="462" stroke="#991b1b" stroke-width="1.6" stroke-dasharray="5,4" marker-end="url(#arrow)"/>

  <!-- Footer Summary -->
  <rect x="28" y="538" width="1052" height="62" rx="8" fill="#0f172a"/>
  <text x="554" y="563" text-anchor="middle" font-size="13" font-weight="700" fill="#f8fafc">PPA 实测对比（NanGate 45nm）：vdot16_acc_csa_pipe2 = 7,826.78 µm² · 112 FFs · 1,080.44 ps (925.5 MHz)</text>
  <text x="554" y="585" text-anchor="middle" font-size="12" fill="#94a3b8">对比现行 8-term vdot_acc_csa_pipe2 (4,271.96 µm² · 133 FFs · 1,195.66 ps)：关键路径缩短 115.22 ps (-9.6%)，吞吐翻倍且 100% 消除 vslidedown.vi</text>
</svg>
"""
    (OUT_DIR / "vimacu_vdot16_datapath.svg").write_text(svg)


def write_ppa_pareto_svg():
    # Exact NanGate45 measured data from SYNTHESIS_LIB_RESULT.txt + SYNTHESIS_V2_ABLATION.md
    points = [
        ("baseline_unit (8-term 串行)", 4173.54, 1829.62, "#94a3b8", 6),
        ("vdot_acc_csa_comb (单拍融合)", 3465.18, 1686.46, "#64748b", 6),
        ("vdot_unit_csa_comb (无累加)", 3242.01, 1402.44, "#64748b", 6),
        ("vdot_unit (单拍平衡树)", 4248.29, 1300.11, "#64748b", 6),
        ("vdot_unit_pipe2 (朴素2级)", 5023.94, 1016.66, "#3b82f6", 7),
        ("vdot_unit_csa_pipe2 (8-term无acc)", 3892.91, 963.69, "#0284c7", 7),
        ("vdot_acc_csa_pipe2 (现行8-term)", 4271.96, 1195.66, "#f59e0b", 8),
        ("vdot_acc_csa_pipe2_opt (8-term缓冲)", 4484.76, 1108.08, "#ea580c", 7),
        ("vdot16_acc_csa_pipe2_cut6 (16-term)", 7744.59, 1308.18, "#8b5cf6", 7),
        ("vdot16_acc_csa_pipe2 (终选Cut@4)", 7826.78, 1080.44, "#16a34a", 10),
    ]
    w, h = 920, 520
    pad_l, pad_r, pad_t, pad_b = 90, 40, 70, 70
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    min_a, max_a = 2800.0, 8400.0
    min_d, max_d = 850.0, 1950.0

    def sx(area):
        return pad_l + (area - min_a) / (max_a - min_a) * pw

    def sy(delay):
        return pad_t + (max_d - delay) / (max_d - min_d) * ph

    elems = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="PingFang SC, Helvetica Neue, Arial, sans-serif">',
        f'<rect width="{w}" height="{h}" fill="#ffffff" rx="12"/>',
        f'<text x="{w/2}" y="32" text-anchor="middle" font-size="18" font-weight="700" fill="#0f172a">NanGate 45nm 各微架构变体 面积 vs 关键路径延迟帕累托分布</text>',
        f'<text x="{w/2}" y="52" text-anchor="middle" font-size="12" fill="#475569">同库 Yosys + ABC NLDM 综合（左下角为更小面积、更低延迟帕累托前沿）</text>',
    ]
    # Grid lines
    for d in range(900, 1901, 200):
        y = sy(d)
        elems.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w-pad_r}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        elems.append(f'<text x="{pad_l-10}" y="{y+4:.1f}" text-anchor="end" font-size="11" fill="#475569">{d} ps</text>')
    for a in range(3000, 8500, 1000):
        x = sx(a)
        elems.append(f'<line x1="{x:.1f}" y1="{pad_t}" x2="{x:.1f}" y2="{h-pad_b}" stroke="#e2e8f0" stroke-width="1"/>')
        elems.append(f'<text x="{x:.1f}" y="{h-pad_b+18}" text-anchor="middle" font-size="11" fill="#475569">{a} µm²</text>')

    # Axes
    elems.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{h-pad_b}" stroke="#334155" stroke-width="1.5"/>')
    elems.append(f'<line x1="{pad_l}" y1="{h-pad_b}" x2="{w-pad_r}" y2="{h-pad_b}" stroke="#334155" stroke-width="1.5"/>')
    elems.append(f'<text x="{w/2}" y="{h-20}" text-anchor="middle" font-size="13" font-weight="600" fill="#1e293b">芯片面积 (µm², NanGate45_typ.lib)</text>')
    elems.append(f'<text x="24" y="{h/2}" text-anchor="middle" font-size="13" font-weight="600" fill="#1e293b" transform="rotate(-90 24 {h/2})">关键路径延迟 (ps)</text>')

    # Points & labels
    for idx, (label, area, delay, color, r) in enumerate(points):
        x, y = sx(area), sy(delay)
        elems.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}" stroke="#0f172a" stroke-width="1.2"/>')
        dx = -10 if area > 7000 else 10
        anchor = "end" if area > 7000 else "start"
        dy = -10 if idx % 2 == 0 else 15
        if "vdot16_acc_csa_pipe2 (终选" in label:
            dy = 18
        elems.append(f'<text x="{x+dx:.1f}" y="{y+dy:.1f}" text-anchor="{anchor}" font-size="11" font-weight="600" fill="#0f172a">{html.escape(label)} ({delay:.0f} ps)</text>')

    elems.append("</svg>")
    (OUT_DIR / "ppa_pareto_nangate45.svg").write_text("\n".join(elems))


def write_perf_comparison_svg():
    # Real measured cycles on Kunminghu V2 RTL + NEMU DiffTest
    # Tiny-LLM 4-token (RVV_QK=1, RMS_SUM_PAIR=1, .balign 64):
    #   scalar=1177282 (omitted or shown as badge), rvv=235056, vdot=208756, vdotacc_v1=96730
    w, h = 920, 440
    bars = [
        ("标准 RVV 强基线 (RVV_QK=1)", 235056, "#64748b", "1.00×"),
        ("单独 vdot.vv (8-term)", 208756, "#3b82f6", "1.13×"),
        ("vdot16acc + 量化融合 (本轮实测)", 96730, "#16a34a", "2.43×"),
    ]
    max_v = 260000.0
    pad_l, pad_r, pad_t, pad_b = 260, 110, 80, 60
    pw = w - pad_l - pad_r

    elems = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="PingFang SC, Helvetica Neue, Arial, sans-serif">',
        f'<rect width="{w}" height="{h}" fill="#ffffff" rx="12"/>',
        f'<text x="{w/2}" y="34" text-anchor="middle" font-size="18" font-weight="700" fill="#0f172a">Tiny-LLM 四 Token 自回归推理实测周期对比（XiangShan × NEMU DiffTest）</text>',
        f'<text x="{w/2}" y="55" text-anchor="middle" font-size="12" fill="#475569">同构建公平对比（RVV_QK=1 · RMS_SUM_PAIR=1 · 64B 对齐 · 标量基准 1,177,282 周期 = 12.17× 相对 vdot16acc）</text>',
    ]
    # Target 90,000 line
    tx = pad_l + (90000.0 / max_v) * pw
    elems.append(f'<line x1="{tx:.1f}" y1="{pad_t-10}" x2="{tx:.1f}" y2="{h-pad_b+10}" stroke="#dc2626" stroke-width="1.8" stroke-dasharray="6,4"/>')
    elems.append(f'<text x="{tx:.1f}" y="{pad_t-15}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#dc2626">目标线 90,000 周期</text>')

    bar_h = 56
    gap = 34
    for i, (label, val, color, spd) in enumerate(bars):
        y = pad_t + 20 + i * (bar_h + gap)
        bw = (val / max_v) * pw
        elems.append(f'<text x="{pad_l-14}" y="{y+bar_h/2+5:.1f}" text-anchor="end" font-size="13" font-weight="600" fill="#0f172a">{html.escape(label)}</text>')
        elems.append(f'<rect x="{pad_l}" y="{y}" width="{bw:.1f}" height="{bar_h}" rx="6" fill="{color}"/>')
        elems.append(f'<text x="{pad_l+bw+10:.1f}" y="{y+bar_h/2+5:.1f}" font-size="13" font-weight="700" fill="#0f172a">{val:,} 拍 ({spd})</text>')

    elems.append("</svg>")
    (OUT_DIR / "perf_comparison.svg").write_text("\n".join(elems))


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_datapath_svg()
    write_ppa_pareto_svg()
    write_perf_comparison_svg()
    print("Generated SVGs in", OUT_DIR)

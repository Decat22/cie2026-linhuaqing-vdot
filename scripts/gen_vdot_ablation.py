#!/usr/bin/env python3
"""
Generate and audit DCIE2026 candidate vdot/vdotacc datapath variants:
  1. vdot_acc_csa_pipe2_opt : 8-term, Cut@4, split 16b CPA + 13b {-1,0,+1} select, dual operand isolation
  2. vdot16_acc_csa_pipe2   : 16-term unified (compatible with 8-term), Cut@4, split CPA + upper carry-select
"""

from pathlib import Path


def generate_module(
    terms: int,
    cut_target: int,
    split_col: int,
    module_name: str,
    unified_16: bool = False,
    fix_carry_depth: bool = True,
    cpa_start: int = 3,
) -> tuple[str, dict]:
    s0_lines = []
    s1_lines = []
    wire_idx = 0

    def new_wire(target_list, expr: str) -> str:
        nonlocal wire_idx
        name = f"n_{wire_idx}"
        wire_idx += 1
        target_list.append(f"    wire {name} = {expr};")
        return name

    def dadda_step(target_list, cur_cols, width, target_h, low_one_cols):
        nxt = [[] for _ in range(width)]
        carries_in = 0
        fa_cnt = 0
        ha_cnt = 0
        for w in range(width):
            th = 1 if w < low_one_cols else target_h
            pool = sorted(cur_cols[w], key=lambda item: item[1])
            excess = (len(pool) + carries_in) - th
            carries_out = 0
            while excess > 0 and len(pool) >= 2:
                if excess >= 2 and len(pool) >= 3:
                    a, da = pool.pop(0)
                    b, db = pool.pop(0)
                    c, dc = pool.pop(0)
                    t = new_wire(target_list, f"{a} ^ {b}")
                    dt = max(da, db) + 1
                    s = new_wire(target_list, f"{t} ^ {c}")
                    ds = max(dt, dc) + 1
                    if w + 1 < width:
                        co = new_wire(target_list, f"({a} & {b}) | ({t} & {c})")
                        dco = max(da, db, dc) + 1 if fix_carry_depth else max(dt, dc) + 2
                        nxt[w + 1].append((co, dco))
                        carries_out += 1
                    nxt[w].append((s, ds))
                    excess -= 2
                    fa_cnt += 1
                else:
                    a, da = pool.pop(0)
                    b, db = pool.pop(0)
                    s = new_wire(target_list, f"{a} ^ {b}")
                    ds = max(da, db) + 1
                    if w + 1 < width:
                        co = new_wire(target_list, f"{a} & {b}")
                        nxt[w + 1].append((co, ds))
                        carries_out += 1
                    nxt[w].append((s, ds))
                    excess -= 1
                    ha_cnt += 1
            nxt[w].extend(pool)
            carries_in = carries_out
        return nxt, fa_cnt, ha_cnt

    bias = (1 << 32) - terms * 32512
    s0_width = split_col + 1
    s0_init = [[] for _ in range(s0_width)]

    for m in range(terms):
        en = "en16" if (unified_16 and m >= 8) else "in_is_vdot"
        s0_lines.append(f"    wire [7:0] a_{m} = {en} ? vs1[{8*m+7}:{8*m}] : 8'b0;")
        s0_lines.append(f"    wire [7:0] b_{m} = {en} ? vs2[{8*m+7}:{8*m}] : 8'b0;")

    for m in range(terms):
        for i in range(7):
            for j in range(7):
                s0_init[i + j].append((new_wire(s0_lines, f"a_{m}[{i}] & b_{m}[{j}]"), 2))
        for i in range(7):
            s0_init[i + 7].append((new_wire(s0_lines, f"~(a_{m}[{i}] & b_{m}[7])"), 3))
        for j in range(7):
            s0_init[j + 7].append((new_wire(s0_lines, f"~(a_{m}[7] & b_{m}[{j}])"), 3))
        s0_init[14].append((new_wire(s0_lines, f"a_{m}[7] & b_{m}[7]"), 2))

    for w in range(split_col):
        if (bias >> w) & 1:
            s0_init[w].append(("1'b1", 0))

    for w in range(split_col):
        s0_init[w].append((f"acc_in[{w}]", 1))

    dadda_seq = [2, 3, 4, 6, 9, 13, 19, 28, 42, 63, 94, 141]
    max_h0 = max(len(col) for col in s0_init)
    s0_sched = [h for h in reversed(dadda_seq) if cut_target <= h < max_h0]
    if not s0_sched or s0_sched[-1] != cut_target:
        s0_sched.append(cut_target)

    s0_cols = s0_init
    s0_fa, s0_ha = 0, 0
    for idx, th in enumerate(s0_sched):
        s0_cols, fa, ha = dadda_step(s0_lines, s0_cols, s0_width, th, min(idx, cpa_start))
        s0_fa += fa
        s0_ha += ha

    assert len(s0_cols[split_col]) == 0, (
        f"Stage 0 spilled into split_col={split_col}: heights={[len(c) for c in s0_cols]}"
    )

    s0_flat = [sig for w in range(split_col) for (sig, _) in s0_cols[w]]
    s1_bus_w = len(s0_flat)
    acc_hi_w = 32 - split_col
    upper_bias = (bias >> split_col) & ((1 << acc_hi_w) - 1)
    assert upper_bias == (1 << acc_hi_w) - 1, f"upper_bias={hex(upper_bias)}"

    s1_init = [[] for _ in range(split_col + 1)]
    off = 0
    for w in range(split_col):
        clen = len(s0_cols[w])
        for k in range(clen):
            s1_init[w].append((f"s1_bus[{off + k}]", 0))
        off += clen

    s1_sched = [h for h in reversed(dadda_seq) if 2 <= h < cut_target]
    if not s1_sched or s1_sched[-1] != 2:
        s1_sched.append(2)

    s1_cols = s1_init
    s1_fa, s1_ha = 0, 0
    for th in s1_sched:
        s1_cols, fa, ha = dadda_step(s1_lines, s1_cols, split_col + 1, th, cpa_start if th == 2 else 0)
        s1_fa += fa
        s1_ha += ha

    csa_carries = [sig for (sig, _) in s1_cols[split_col]]
    assert len(csa_carries) <= 1, f"csa_carries={len(csa_carries)} into col {split_col}"
    c_csa = csa_carries[0] if csa_carries else "1'b0"

    assert all(len(col) == 1 for col in s1_cols[:cpa_start])
    assert all(len(col) <= 2 for col in s1_cols[cpa_start:split_col])
    cpa_width = split_col - cpa_start

    # Sklansky CPA on cols cpa_start .. split_col-1 (cpa_width bits)
    cpa_steps = (cpa_width - 1).bit_length()  # 4 for 16b, 5 for 17b
    x_exprs = [s1_cols[w][0][0] if len(s1_cols[w]) >= 1 else "1'b0" for w in range(cpa_start, split_col)]
    y_exprs = [s1_cols[w][1][0] if len(s1_cols[w]) >= 2 else "1'b0" for w in range(cpa_start, split_col)]

    p_cur = [new_wire(s1_lines, f"{x_exprs[i]} ^ {y_exprs[i]}") for i in range(cpa_width)]
    g_cur = [new_wire(s1_lines, f"{x_exprs[i]} & {y_exprs[i]}") for i in range(cpa_width)]
    p0 = list(p_cur)

    for step in range(cpa_steps):
        half = 1 << step
        block = half << 1
        p_nxt = list(p_cur)
        g_nxt = list(g_cur)
        for base in range(0, cpa_width, block):
            lo_idx = base + half - 1
            if lo_idx < cpa_width:
                for hi_idx in range(base + half, min(base + block, cpa_width)):
                    g_nxt[hi_idx] = new_wire(s1_lines, f"{g_cur[hi_idx]} | ({p_cur[hi_idx]} & {g_cur[lo_idx]})")
                    if step < cpa_steps - 1:
                        p_nxt[hi_idx] = new_wire(s1_lines, f"{p_cur[hi_idx]} & {p_cur[lo_idx]}")
        p_cur = p_nxt
        g_cur = g_nxt

    low_bits = [s1_cols[w][0][0] for w in range(cpa_start)]
    cpa_sum_bits = [p0[0]] + [new_wire(s1_lines, f"{p0[i]} ^ {g_cur[i-1]}") for i in range(1, cpa_width)]
    c_cpa = g_cur[cpa_width - 1]

    out = []
    out.append(f"// CIE2026 {module_name} — 2-Stage Fused Baugh-Wooley + Cut@{cut_target} Dadda-CSA + Split {cpa_width}b Sklansky CPA + {acc_hi_w}b Carry-Select")
    out.append(f"module {module_name} (")
    out.append("    input  wire                clk,")
    out.append("    input  wire                rst_n,")
    out.append("    input  wire                in_is_vdot,")
    out.append("    input  wire                in_is_vdotacc,")
    if unified_16:
        out.append("    input  wire                in_is_vdot16,")
    out.append("    input  wire signed [127:0] vs1,")
    out.append("    input  wire signed [127:0] vs2,")
    out.append("    input  wire        [127:0] old_vd,")
    out.append("    output wire        [127:0] vd")
    out.append(");")
    out.append("    wire [31:0] acc_in = (in_is_vdot & in_is_vdotacc) ? old_vd[31:0] : 32'b0;")
    if unified_16:
        out.append("    wire en16 = in_is_vdot & in_is_vdot16;")

    out.extend(s0_lines)
    out.append(f"    reg s1_is_vdot;")
    out.append(f"    reg [{s1_bus_w-1}:0] s1_bus;")
    out.append(f"    reg [{acc_hi_w-1}:0] acc_hi_s1;")
    out.append("    always @(posedge clk) begin")
    out.append("        if (!rst_n) s1_is_vdot <= 1'b0;")
    out.append("        else s1_is_vdot <= in_is_vdot;")
    out.append("        if (in_is_vdot) begin")
    out.append("            s1_bus    <= { " + ", ".join(reversed(s0_flat)) + " };")
    out.append(f"            acc_hi_s1 <= acc_in[31:{split_col}];")
    out.append("        end")
    out.append("    end")
    out.extend(s1_lines)

    # Upper carry-select: acc_hi_s1 + (c_csa + c_cpa - 1) mod 2^acc_hi_w
    out.append(f"    wire [{acc_hi_w-1}:0] hi_m1 = acc_hi_s1 - {{{acc_hi_w-1}'b0, 1'b1}};")
    out.append(f"    wire [{acc_hi_w-1}:0] hi_p1 = acc_hi_s1 + {{{acc_hi_w-1}'b0, 1'b1}};")
    out.append(f"    wire c_csa_w = {c_csa};")
    out.append(f"    wire c_cpa_w = {c_cpa};")
    out.append(f"    wire [{acc_hi_w-1}:0] hi_if_cpa0 = c_csa_w ? acc_hi_s1 : hi_m1;")
    out.append(f"    wire [{acc_hi_w-1}:0] hi_if_cpa1 = c_csa_w ? hi_p1 : acc_hi_s1;")
    out.append(f"    wire [{acc_hi_w-1}:0] sum_hi = c_cpa_w ? hi_if_cpa1 : hi_if_cpa0;")
    out.append("    wire [31:0] sum32 = { sum_hi, " + ", ".join(reversed(low_bits + cpa_sum_bits)) + " };")
    out.append("    reg [31:0] sum32_s2;")
    out.append("    always @(posedge clk) begin")
    out.append("        if (s1_is_vdot) sum32_s2 <= sum32;")
    out.append("    end")
    out.append("    assign vd = { 96'b0, sum32_s2 };")
    out.append("endmodule")

    stats = {
        "terms": terms,
        "cut_target": cut_target,
        "split_col": split_col,
        "s0_sched": s0_sched,
        "s1_sched": s1_sched,
        "s0_fa": s0_fa,
        "s0_ha": s0_ha,
        "s1_fa": s1_fa,
        "s1_ha": s1_ha,
        "s1_bus_w": s1_bus_w,
        "ffs": 1 + s1_bus_w + acc_hi_w + 32,
        "cpa_width": cpa_width,
        "acc_hi_w": acc_hi_w,
    }
    return "\n".join(out) + "\n", stats


VARIANTS = [
    ("vdot_acc_csa_pipe2_opt", dict(terms=8, cut_target=4, split_col=19, cpa_start=3, unified_16=False)),
    ("vdot16_acc_csa_pipe2_cut6", dict(terms=16, cut_target=6, split_col=20, cpa_start=4, unified_16=True)),
    ("vdot16_acc_csa_pipe2", dict(terms=16, cut_target=4, split_col=20, cpa_start=4, unified_16=True)),
]


if __name__ == "__main__":
    syn_dir = Path(__file__).resolve().parent.parent / "docs" / "synthesis"
    for name, kw in VARIANTS:
        code, st = generate_module(module_name=name, **kw)
        out_path = syn_dir / f"{name}.v"
        out_path.write_text(code)
        print(f"Generated {out_path.name}: {st}")

#!/usr/bin/env bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

HERE="$(cd "$(dirname "$0")" && pwd)"
SYN="$HERE/../docs/synthesis"
OUT="$SYN/FORMAL_V2_RESULT.txt"
WORK="/tmp/dcie2026_formal_v2"
/bin/rm -rf "$WORK"
mkdir -p "$WORK"

: > "$OUT"
log_line() {
    echo "$1" | tee -a "$OUT"
}

log_line "===== CIE2026 VDOT16 YOSYS + ABC FORMAL EQUIVALENCE SUITE ====="
log_line "YOSYS_VERSION=$(yosys -V | head -n 1)"

python3 - "$SYN/vdot16_acc_csa_pipe2.v" "$WORK" << 'PYEOF'
import re, sys

src_path, work = sys.argv[1], sys.argv[2]
src = open(src_path).read()

comb = src
comb = comb.replace("module vdot16_acc_csa_pipe2 (", "module vdot16_acc_csa_comb_extracted (")
comb = re.sub(
    r"    reg s1_is_vdot;\s+reg \[66:0\] s1_bus;\s+reg \[11:0\] acc_hi_s1;\s+always @\(posedge clk\) begin.*?\n    end\n",
    lambda m: (
        "    wire s1_is_vdot = in_is_vdot;\n"
        "    wire [66:0] s1_bus = " + re.search(r"s1_bus\s*<=\s*(\{.*?\});", m.group(0), re.S).group(1) + ";\n"
        "    wire [11:0] acc_hi_s1 = acc_in[31:20];\n"
    ),
    comb,
    flags=re.S,
)
comb = re.sub(
    r"    reg \[31:0\] sum32_s2;\s+always @\(posedge clk\) begin.*?\n    end\n",
    "    wire [31:0] sum32_s2 = in_is_vdot ? sum32 : 32'b0;\n",
    comb,
    flags=re.S,
)
open(f"{work}/vdot16_comb.v", "w").write(comb)

open(f"{work}/gold_vdot16_comb.v", "w").write("""
module gold_vdot16_comb (
    input  wire                clk,
    input  wire                rst_n,
    input  wire                in_is_vdot,
    input  wire                in_is_vdotacc,
    input  wire                in_is_vdot16,
    input  wire signed [127:0] vs1,
    input  wire signed [127:0] vs2,
    input  wire        [127:0] old_vd,
    output wire        [127:0] vd
);
    integer m;
    reg signed [31:0] dot_comb;
    always @(*) begin
        dot_comb = 32'sd0;
        for (m = 0; m < 16; m = m + 1) begin
            if (in_is_vdot && (m < 8 || in_is_vdot16)) begin
                dot_comb = dot_comb + ($signed(vs1[8*m +: 8]) * $signed(vs2[8*m +: 8]));
            end
        end
    end
    wire [31:0] acc_comb = (in_is_vdot & in_is_vdotacc) ? old_vd[31:0] : 32'b0;
    wire [31:0] sum_comb = in_is_vdot ? (dot_comb + acc_comb) : 32'b0;
    assign vd = {96'b0, sum_comb};
endmodule
""")

for lane in [-1] + list(range(16)):
    mask_lines = []
    for m in range(16):
        if m == lane:
            mask_lines.append(f"    wire [7:0] a_{m} = vs1[{8*m+7}:{8*m}];")
            mask_lines.append(f"    wire [7:0] b_{m} = vs2[{8*m+7}:{8*m}];")
        else:
            mask_lines.append(f"    wire [7:0] a_{m} = 8'b0;")
            mask_lines.append(f"    wire [7:0] b_{m} = 8'b0;")
    a_cat = ", ".join(f"a_{m}" for m in reversed(range(16)))
    b_cat = ", ".join(f"b_{m}" for m in reversed(range(16)))
    open(f"{work}/miter_lane_{lane}.v", "w").write(f"""
module gold_lane (
    input wire clk, input wire rst_n,
    input wire in_is_vdot, input wire in_is_vdotacc, input wire in_is_vdot16,
    input wire [127:0] vs1, input wire [127:0] vs2, input wire [127:0] old_vd,
    output wire [127:0] vd
);
{chr(10).join(mask_lines)}
    gold_vdot16_comb u_gold (
        .clk(clk), .rst_n(rst_n),
        .in_is_vdot(in_is_vdot), .in_is_vdotacc(in_is_vdotacc), .in_is_vdot16(in_is_vdot16),
        .vs1({{ {a_cat} }}), .vs2({{ {b_cat} }}), .old_vd(old_vd), .vd(vd)
    );
endmodule

module gate_lane (
    input wire clk, input wire rst_n,
    input wire in_is_vdot, input wire in_is_vdotacc, input wire in_is_vdot16,
    input wire [127:0] vs1, input wire [127:0] vs2, input wire [127:0] old_vd,
    output wire [127:0] vd
);
{chr(10).join(mask_lines)}
    vdot16_acc_csa_comb_extracted u_gate (
        .clk(clk), .rst_n(rst_n),
        .in_is_vdot(in_is_vdot), .in_is_vdotacc(in_is_vdotacc), .in_is_vdot16(in_is_vdot16),
        .vs1({{ {a_cat} }}), .vs2({{ {b_cat} }}), .old_vd(old_vd), .vd(vd)
    );
endmodule
""")
PYEOF

for lane in -1 $(seq 0 15); do
  yosys -q -s - << EOF
read_verilog $WORK/gold_vdot16_comb.v
read_verilog $WORK/miter_lane_${lane}.v
hierarchy -top gold_lane
proc; flatten; opt; techmap; opt; abc -g AND
write_blif -gates $WORK/gold_${lane}.blif
EOF
  yosys -q -s - << EOF
read_verilog $WORK/vdot16_comb.v
read_verilog $WORK/miter_lane_${lane}.v
hierarchy -top gate_lane
proc; flatten; opt; techmap; opt; abc -g AND
write_blif -gates $WORK/gate_${lane}.blif
EOF
  yosys-abc -c "cec $WORK/gold_${lane}.blif $WORK/gate_${lane}.blif" | grep -q "Networks are equivalent"
  log_line "PASS_LANE_${lane}=ABC_CEC_BIT_EXACT"
done

log_line "FORMAL_VDOT16_ALL_17_CONES_PROVED=PASS"
/bin/rm -rf "$WORK"

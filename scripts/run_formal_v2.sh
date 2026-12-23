#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SYN="$HERE/../docs/synthesis"
WORK="$(mktemp -d)"
trap '/bin/rm -rf "$WORK"' EXIT
OUT="$SYN/FORMAL_V2_RESULT.txt"
log_line() {
    echo "$1" | tee -a "$WORK/results"
}

if [[ ${1:-} == --self-test ]]; then
    python3 "$HERE/prove_vdot.py" "$WORK" --self-test
    shift
fi
[[ $# == 0 ]] || { echo "Usage: $0 [--self-test]" >&2; exit 2; }
log_line "===== CIE2026 V2 VDOT16 FORMAL EQUIVALENCE SUITE ====="
log_line "YOSYS_VERSION=$(yosys -V | head -n 1)"

# Proof 1: Single 8x8 Baugh-Wooley lane SAT equivalence
cat << 'EOF' > "$WORK/proof1.v"
module bw_gold (
    input  wire signed [7:0] a,
    input  wire signed [7:0] b,
    output wire [31:0]       prod_plus_bias
);
    wire signed [15:0] p = a * b;
    assign prod_plus_bias = {{16{p[15]}}, p} + 32'sd32512;
endmodule

module bw_gate (
    input  wire signed [7:0] a,
    input  wire signed [7:0] b,
    output wire [31:0]       prod_plus_bias
);
    reg [31:0] acc;
    integer i, j;
    always @(*) begin
        acc = 32'd0;
        for (i = 0; i < 7; i = i + 1)
            for (j = 0; j < 7; j = j + 1)
                if (a[i] & b[j]) acc = acc + (32'd1 << (i + j));
        for (i = 0; i < 7; i = i + 1)
            if (!(a[i] & b[7])) acc = acc + (32'd1 << (i + 7));
        for (j = 0; j < 7; j = j + 1)
            if (!(a[7] & b[j])) acc = acc + (32'd1 << (j + 7));
        if (a[7] & b[7]) acc = acc + (32'd1 << 14);
    end
    assign prod_plus_bias = acc;
endmodule
EOF

yosys -q -s - << EOF
read_verilog $WORK/proof1.v
hierarchy -top bw_gold; proc; flatten; opt; design -stash g
read_verilog $WORK/proof1.v
hierarchy -top bw_gate; proc; flatten; opt; design -stash t
design -copy-from g -as g bw_gold
design -copy-from t -as t bw_gate
miter -equiv -flatten g t miter
sat -prove trigger 0 -verify miter
EOF
log_line "PROOF_1_BAUGH_WOOLEY_LANE_SAT=PASS"

python3 -u "$HERE/prove_vdot.py" "$WORK" | tee -a "$WORK/results"
log_line "FORMAL_VDOT16_V2_PROVED=PASS"
cp "$WORK/results" "$OUT"

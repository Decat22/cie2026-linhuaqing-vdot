// CIE2026 vdot.vv datapath — Verilog equivalent of VIMacU.scala (combinational)
// 8x true signed INT8 multipliers (8x8->16) + 3-level balanced adder tree
// (16->17->18->19 bit) + 32-bit sign extension + upper 96-bit zero clear.
module vdot_unit (
    input  wire signed [127:0] vs1,
    input  wire signed [127:0] vs2,
    output wire        [127:0] vd
);
    wire signed [7:0] a0 = vs1[7:0],   b0 = vs2[7:0];
    wire signed [7:0] a1 = vs1[15:8],  b1 = vs2[15:8];
    wire signed [7:0] a2 = vs1[23:16], b2 = vs2[23:16];
    wire signed [7:0] a3 = vs1[31:24], b3 = vs2[31:24];
    wire signed [7:0] a4 = vs1[39:32], b4 = vs2[39:32];
    wire signed [7:0] a5 = vs1[47:40], b5 = vs2[47:40];
    wire signed [7:0] a6 = vs1[55:48], b6 = vs2[55:48];
    wire signed [7:0] a7 = vs1[63:56], b7 = vs2[63:56];

    // 8 signed INT8 x INT8 -> INT16 products
    wire signed [15:0] p0 = a0 * b0;
    wire signed [15:0] p1 = a1 * b1;
    wire signed [15:0] p2 = a2 * b2;
    wire signed [15:0] p3 = a3 * b3;
    wire signed [15:0] p4 = a4 * b4;
    wire signed [15:0] p5 = a5 * b5;
    wire signed [15:0] p6 = a6 * b6;
    wire signed [15:0] p7 = a7 * b7;

    // Level 1: 8 -> 4, width 16 -> 17
    wire signed [16:0] s0 = p0 + p1;
    wire signed [16:0] s1 = p2 + p3;
    wire signed [16:0] s2 = p4 + p5;
    wire signed [16:0] s3 = p6 + p7;

    // Level 2: 4 -> 2, width 17 -> 18
    wire signed [17:0] t0 = s0 + s1;
    wire signed [17:0] t1 = s2 + s3;

    // Level 3: 2 -> 1, width 18 -> 19
    wire signed [18:0] sum19 = t0 + t1;

    // Sign-extend 19 -> 32 bits, zero-pad upper 96 bits
    wire signed [31:0] sum32 = sum19;
    assign vd = {96'b0, sum32};
endmodule

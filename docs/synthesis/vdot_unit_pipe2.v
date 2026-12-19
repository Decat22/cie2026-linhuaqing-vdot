// CIE2026 vdot.vv 2-stage balanced pipeline datapath
// Matches optimized VIMacU.scala (CertainLatency(2) + operand isolation):
//   Stage 0: operand-gated 8x signed INT8 multipliers -> 8x 16-bit product regs
//   Stage 1: 3-level balanced reduction tree (16->17->18->19 bit) -> 19-bit sum reg
//   Output : sign-extend 19->32 bit and zero-pad upper 96 bits
module vdot_unit_pipe2 (
    input  wire                clk,
    input  wire                rst_n,
    input  wire                in_is_vdot,
    input  wire signed [127:0] vs1,
    input  wire signed [127:0] vs2,
    output wire        [127:0] vd
);
    // Stage 0: operand isolation + 8 signed INT8 x INT8 multipliers
    wire signed [7:0] a0 = in_is_vdot ? $signed(vs1[7:0])   : 8'sd0;
    wire signed [7:0] a1 = in_is_vdot ? $signed(vs1[15:8])  : 8'sd0;
    wire signed [7:0] a2 = in_is_vdot ? $signed(vs1[23:16]) : 8'sd0;
    wire signed [7:0] a3 = in_is_vdot ? $signed(vs1[31:24]) : 8'sd0;
    wire signed [7:0] a4 = in_is_vdot ? $signed(vs1[39:32]) : 8'sd0;
    wire signed [7:0] a5 = in_is_vdot ? $signed(vs1[47:40]) : 8'sd0;
    wire signed [7:0] a6 = in_is_vdot ? $signed(vs1[55:48]) : 8'sd0;
    wire signed [7:0] a7 = in_is_vdot ? $signed(vs1[63:56]) : 8'sd0;

    wire signed [7:0] b0 = in_is_vdot ? $signed(vs2[7:0])   : 8'sd0;
    wire signed [7:0] b1 = in_is_vdot ? $signed(vs2[15:8])  : 8'sd0;
    wire signed [7:0] b2 = in_is_vdot ? $signed(vs2[23:16]) : 8'sd0;
    wire signed [7:0] b3 = in_is_vdot ? $signed(vs2[31:24]) : 8'sd0;
    wire signed [7:0] b4 = in_is_vdot ? $signed(vs2[39:32]) : 8'sd0;
    wire signed [7:0] b5 = in_is_vdot ? $signed(vs2[47:40]) : 8'sd0;
    wire signed [7:0] b6 = in_is_vdot ? $signed(vs2[55:48]) : 8'sd0;
    wire signed [7:0] b7 = in_is_vdot ? $signed(vs2[63:56]) : 8'sd0;

    wire signed [15:0] p0_s0 = a0 * b0;
    wire signed [15:0] p1_s0 = a1 * b1;
    wire signed [15:0] p2_s0 = a2 * b2;
    wire signed [15:0] p3_s0 = a3 * b3;
    wire signed [15:0] p4_s0 = a4 * b4;
    wire signed [15:0] p5_s0 = a5 * b5;
    wire signed [15:0] p6_s0 = a6 * b6;
    wire signed [15:0] p7_s0 = a7 * b7;

    reg                s1_is_vdot;
    reg signed [15:0]  p0_s1, p1_s1, p2_s1, p3_s1;
    reg signed [15:0]  p4_s1, p5_s1, p6_s1, p7_s1;

    always @(posedge clk) begin
        if (!rst_n) begin
            s1_is_vdot <= 1'b0;
        end else begin
            s1_is_vdot <= in_is_vdot;
            if (in_is_vdot) begin
                p0_s1 <= p0_s0; p1_s1 <= p1_s0; p2_s1 <= p2_s0; p3_s1 <= p3_s0;
                p4_s1 <= p4_s0; p5_s1 <= p5_s0; p6_s1 <= p6_s0; p7_s1 <= p7_s0;
            end
        end
    end

    // Stage 1: 3-level balanced reduction tree (16 -> 17 -> 18 -> 19 signed bits)
    wire signed [16:0] s0 = p0_s1 + p1_s1;
    wire signed [16:0] s1 = p2_s1 + p3_s1;
    wire signed [16:0] s2 = p4_s1 + p5_s1;
    wire signed [16:0] s3 = p6_s1 + p7_s1;

    wire signed [17:0] t0 = s0 + s1;
    wire signed [17:0] t1 = s2 + s3;

    wire signed [18:0] sum19_s1 = t0 + t1;

    reg signed [18:0] sum19_s2;
    always @(posedge clk) begin
        if (s1_is_vdot) begin
            sum19_s2 <= sum19_s1;
        end
    end

    wire signed [31:0] sum32 = sum19_s2;
    assign vd = {96'b0, sum32};
endmodule

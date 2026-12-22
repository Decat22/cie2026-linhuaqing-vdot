// Isolated area/timing experiment. LANES=8 implements the current dot width.
// LANES=16 consumes both halves of the inputs and requires a separate ISA op.
module vdot_booth #(parameter LANES = 8) (
    input wire clk, rst_n, in_is_vdot, in_is_vdotacc,
    input wire [127:0] vs1, vs2, old_vd,
    output wire [127:0] vd
);
    // Each of four unsigned row sums is at most 16 * (511 + 1).
    reg [13:0] partial [0:3];
    reg [31:0] acc;
    reg valid;
    reg [31:0] result;
    genvar r, m;
    generate for (r = 0; r < 4; r = r + 1) begin : digit
        wire [13:0] sum [0:LANES];
        assign sum[0] = 0;
        for (m = 0; m < LANES; m = m + 1) begin : lane
            wire [7:0] a = in_is_vdot ? vs1[8*m +: 8] : 8'b0;
            wire [8:0] b = {vs2[8*m +: 8], 1'b0};
            wire [2:0] code = b[2*r +: 3];
            wire one = code[1] ^ code[0];
            wire two = !one && (code[2] ^ code[1]);
            wire neg = code[2] && !(code[1] && code[0]);
            wire [8:0] x = one ? {a[7], a} : two ? {a, 1'b0} : 9'b0;
            // Flip the sign bit to bias by 256. Keep +1 in the wide sum.
            wire [8:0] biased = x ^ {9{neg}} ^ 9'h100;
            assign sum[m+1] = sum[m] + biased + neg;
        end
        always @(posedge clk)
            if (rst_n && in_is_vdot) partial[r] <= sum[LANES];
    end endgenerate

    localparam [31:0] BIAS = LANES * 256 * (1 + 4 + 16 + 64);
    // Even the conservative bound LANES * 512 * 85 fits W bits.
    // Adding acc[W-1:0] can therefore carry only once into the upper word.
    localparam W = LANES == 8 ? 19 : 20;
    wire [W:0] lo = acc[W-1:0] + partial[0] + (partial[1] << 2)
                      + (partial[2] << 4) + (partial[3] << 6);
    wire [31-W:0] hi = lo[W] ? acc[31:W] + 1'b1 : acc[31:W];
    always @(posedge clk) begin
        valid <= rst_n && in_is_vdot;
        if (rst_n && in_is_vdot)
            acc <= (in_is_vdotacc ? old_vd[31:0] : 0) - BIAS;
        if (valid) result <= {hi, lo[W-1:0]};
    end
    assign vd = {96'b0, result};
endmodule

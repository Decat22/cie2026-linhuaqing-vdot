// CIE2026 — Top wrapper instantiating all 8 datapath variants for Verilator 1M-cycle verification
module vdot_all_variants_top (
    input  wire                clk,
    input  wire                rst_n,
    input  wire                in_is_vdot,
    input  wire                in_is_vdotacc,
    input  wire                in_is_vdot16,
    input  wire signed [127:0] vs1,
    input  wire signed [127:0] vs2,
    input  wire        [127:0] old_vd,
    output wire        [127:0] vd_base,
    output wire        [127:0] vd_tree,
    output wire        [127:0] vd_csa_comb,
    output wire        [127:0] vd_pipe2,
    output wire        [127:0] vd_csa_pipe2,
    output wire        [127:0] vd_acc_csa_comb,
    output wire        [127:0] vd_acc_csa_pipe2,
    output wire        [127:0] vd16_acc_csa_pipe2
);
    baseline_unit       u_base         (.vs1(vs1), .vs2(vs2), .vd(vd_base));
    vdot_unit           u_tree         (.vs1(vs1), .vs2(vs2), .vd(vd_tree));
    vdot_unit_csa_comb  u_csa_comb     (.vs1(vs1), .vs2(vs2), .vd(vd_csa_comb));
    vdot_unit_pipe2     u_pipe2        (.clk(clk), .rst_n(rst_n), .in_is_vdot(in_is_vdot), .vs1(vs1), .vs2(vs2), .vd(vd_pipe2));
    vdot_unit_csa_pipe2 u_csa_pipe2    (.clk(clk), .rst_n(rst_n), .in_is_vdot(in_is_vdot), .vs1(vs1), .vs2(vs2), .vd(vd_csa_pipe2));
    vdot_acc_csa_comb   u_acc_csa_comb (.in_is_vdotacc(in_is_vdotacc), .vs1(vs1), .vs2(vs2), .old_vd(old_vd), .vd(vd_acc_csa_comb));
    vdot_acc_csa_pipe2  u_acc_csa_pipe2(.clk(clk), .rst_n(rst_n), .in_is_vdot(in_is_vdot), .in_is_vdotacc(in_is_vdotacc), .vs1(vs1), .vs2(vs2), .old_vd(old_vd), .vd(vd_acc_csa_pipe2));
    vdot16_acc_csa_pipe2 u_unified (
        .clk(clk), .rst_n(rst_n), .in_is_vdot(in_is_vdot),
        .in_is_vdot16(in_is_vdot16), .in_is_vdotacc(in_is_vdotacc),
        .vs1(vs1), .vs2(vs2), .old_vd(old_vd), .vd(vd16_acc_csa_pipe2)
    );
endmodule

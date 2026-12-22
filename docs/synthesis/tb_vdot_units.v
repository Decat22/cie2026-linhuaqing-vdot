`timescale 1ns/1ps

// CIE2026 — Functional & 2-stage pipeline equivalence testbench
// Verifies all 7 datapath variants:
//   1. baseline_unit       (serial ripple-CPA chain)
//   2. vdot_unit           (balanced tree)
//   3. vdot_unit_csa_comb  (fused Baugh-Wooley + Dadda-CSA + 16b Sklansky)
//   4. vdot_unit_pipe2     (2-stage balanced pipeline + operand gating)
//   5. vdot_unit_csa_pipe2 (2-stage fused Baugh-Wooley + Dadda-CSA + 16b Sklansky)
//   6. vdot_acc_csa_comb   (1-stage fused vdot.vv + vdotacc.vv + 29b Sklansky)
//   7. vdot_acc_csa_pipe2  (2-stage fused vdot.vv + vdotacc.vv + 29b Sklansky)
// against golden signed INT8 dot-product and accumulate models.
module tb_vdot_units;
    reg                 clk = 1'b0;
    reg                 rst_n = 1'b0;
    reg                 in_is_vdot = 1'b0;
    reg                 in_is_vdotacc = 1'b0;
    reg  signed [127:0] vs1 = 128'sd0;
    reg  signed [127:0] vs2 = 128'sd0;
    reg         [127:0] old_vd = 128'd0;

    wire [127:0] vd_base;
    wire [127:0] vd_tree;
    wire [127:0] vd_csa_comb;
    wire [127:0] vd_pipe2;
    wire [127:0] vd_csa_pipe2;
    wire [127:0] vd_acc_csa_comb;
    wire [127:0] vd_acc_csa_pipe2;

    always #5 clk = ~clk;

    baseline_unit u_base (
        .vs1(vs1),
        .vs2(vs2),
        .vd (vd_base)
    );

    vdot_unit u_tree (
        .vs1(vs1),
        .vs2(vs2),
        .vd (vd_tree)
    );

    vdot_unit_csa_comb u_csa_comb (
        .vs1(vs1),
        .vs2(vs2),
        .vd (vd_csa_comb)
    );

    vdot_unit_pipe2 u_pipe2 (
        .clk       (clk),
        .rst_n     (rst_n),
        .in_is_vdot(in_is_vdot),
        .vs1       (vs1),
        .vs2       (vs2),
        .vd        (vd_pipe2)
    );

    vdot_unit_csa_pipe2 u_csa_pipe2 (
        .clk       (clk),
        .rst_n     (rst_n),
        .in_is_vdot(in_is_vdot),
        .vs1       (vs1),
        .vs2       (vs2),
        .vd        (vd_csa_pipe2)
    );

    vdot_acc_csa_comb u_acc_csa_comb (
        .in_is_vdotacc(in_is_vdotacc),
        .vs1          (vs1),
        .vs2          (vs2),
        .old_vd       (old_vd),
        .vd           (vd_acc_csa_comb)
    );

    vdot_acc_csa_pipe2 u_acc_csa_pipe2 (
        .clk          (clk),
        .rst_n        (rst_n),
        .in_is_vdot   (in_is_vdot),
        .in_is_vdotacc(in_is_vdotacc),
        .vs1          (vs1),
        .vs2          (vs2),
        .old_vd       (old_vd),
        .vd           (vd_acc_csa_pipe2)
    );

    integer pass_cnt = 0;
    integer fail_cnt = 0;
    integer seed = 32'h20261219;

    function signed [31:0] golden_vdot;
        input [127:0] a;
        input [127:0] b;
        integer i;
        reg signed [7:0] ai, bi;
        reg signed [31:0] acc;
        begin
            acc = 32'sd0;
            for (i = 0; i < 8; i = i + 1) begin
                ai = a[8*i +: 8];
                bi = b[8*i +: 8];
                acc = acc + (ai * bi);
            end
            golden_vdot = acc;
        end
    endfunction

    task check_case;
        input [127:0] a;
        input [127:0] b;
        input [127:0] oldv;
        input         is_acc;
        input [127:0] label;
        reg signed [31:0] exp_dot32;
        reg        [31:0] exp_acc32;
        reg       [127:0] exp_dot128;
        reg       [127:0] exp_acc128;
        reg comb_ok;
        begin
            @(negedge clk);
            vs1 = a;
            vs2 = b;
            old_vd = oldv;
            in_is_vdot = 1'b1;
            in_is_vdotacc = is_acc;
            #1;
            exp_dot32  = golden_vdot(a, b);
            exp_acc32  = exp_dot32 + (is_acc ? oldv[31:0] : 32'd0);
            exp_dot128 = {96'b0, exp_dot32};
            exp_acc128 = {96'b0, exp_acc32};

            comb_ok = (vd_base === exp_dot128) &&
                      (vd_tree === exp_dot128) &&
                      (vd_csa_comb === exp_dot128) &&
                      (vd_acc_csa_comb === exp_acc128);
            if (!comb_ok) begin
                $display("FAIL [COMB] %0s (acc=%b): exp_dot=%h exp_acc=%h base=%h tree=%h csa_comb=%h acc_comb=%h",
                         label, is_acc, exp_dot128, exp_acc128,
                         vd_base, vd_tree, vd_csa_comb, vd_acc_csa_comb);
                fail_cnt = fail_cnt + 1;
            end

            // Stage 0 -> Stage 1 (rising edge 1)
            @(posedge clk);
            // Deassert in_is_vdot and inject junk operands on next cycle
            // to verify operand isolation & pipeline hold
            @(negedge clk);
            in_is_vdot = 1'b0;
            in_is_vdotacc = ~is_acc;
            vs1 = 128'hdead_beef_cafe_babe_7f7f_7f7f_8080_8080;
            vs2 = 128'h1234_5678_9abc_def0_8080_8080_7f7f_7f7f;
            old_vd = 128'hffff_ffff_ffff_ffff_5555_5555_aaaa_aaaa;

            // Stage 1 -> Output (rising edge 2 = exact CertainLatency(2))
            @(posedge clk);
            #1;
            if ((vd_pipe2 !== exp_dot128) ||
                (vd_csa_pipe2 !== exp_dot128) ||
                (vd_acc_csa_pipe2 !== exp_acc128)) begin
                $display("FAIL [PIPE2] %0s (acc=%b): exp_dot=%h exp_acc=%h pipe2=%h csa_pipe2=%h acc_pipe2=%h",
                         label, is_acc, exp_dot128, exp_acc128,
                         vd_pipe2, vd_csa_pipe2, vd_acc_csa_pipe2);
                fail_cnt = fail_cnt + 1;
            end else if (comb_ok) begin
                pass_cnt = pass_cnt + 1;
            end
        end
    endtask

    integer k;
    reg [127:0] ra, rb, rold;

    initial begin
        rst_n = 1'b0;
        repeat (2) @(posedge clk);
        rst_n = 1'b1;

        // 1. Official directed cases (including upper-half poison, vdot.vv & vdotacc.vv)
        check_case(
            128'h5566_7788_99aa_bbcc_0807_0605_0403_0201,
            128'h1122_3344_5566_7788_0101_0101_0101_0101,
            128'hfedc_ba98_7654_3210_dead_beef_1234_5678,
            1'b0,
            "positive_36_vdot"
        );
        check_case(
            128'h5566_7788_99aa_bbcc_0807_0605_0403_0201,
            128'h1122_3344_5566_7788_0101_0101_0101_0101,
            128'hfedc_ba98_7654_3210_dead_beef_0000_0064,
            1'b1,
            "positive_36_acc100"
        );
        // Negative: [1..8] . [-1..-1] = -36
        check_case(
            128'haabb_ccdd_eeff_1234_0807_0605_0403_0201,
            128'hfedc_ba98_7654_3210_ffff_ffff_ffff_ffff,
            128'h1111_2222_3333_4444_5555_6666_0000_0024,
            1'b1,
            "negative_m36_acc36"
        );
        // Max positive: 8 * (-128) * (-128) = +131072 (0x00020000)
        check_case(
            128'h7f7f_7f7f_7f7f_7f7f_8080_8080_8080_8080,
            128'h7f7f_7f7f_7f7f_7f7f_8080_8080_8080_8080,
            128'haaaa_bbbb_cccc_dddd_eeee_ffff_7fff_ffff,
            1'b1,
            "max_pos_wrap_acc"
        );
        // Max negative: 8 * (-128) * (127) = -130048 (0xfffe0400)
        check_case(
            128'h0102_0304_0506_0708_8080_8080_8080_8080,
            128'h8182_8384_8586_8788_7f7f_7f7f_7f7f_7f7f,
            128'h0000_0000_0000_0000_0000_0000_8000_0000,
            1'b1,
            "max_neg_wrap_acc"
        );
        // Official mixed + upper-half poison = 127
        check_case(
            128'h6665_6463_584d_4237_807f_0080_7f00_807f,
            128'h9a9b_9c9d_a8b3_bec9_0000_80ff_ff7f_0102,
            128'hdead_beef_cafe_babe_0123_4567_ffff_ff81,
            1'b1,
            "mixed_poison_acc_zero"
        );
        // All zeros in low 8 bytes, non-zero in high 8 bytes = 0
        check_case(
            128'hffff_ffff_ffff_ffff_0000_0000_0000_0000,
            128'h7f7f_7f7f_7f7f_7f7f_0000_0000_0000_0000,
            128'hffff_ffff_ffff_ffff_ffff_ffff_ffff_ffff,
            1'b0,
            "zero_with_poison_vdot"
        );

        // 2. 1024 randomized signed INT8 vectors with non-zero upper poison (vdot + vdotacc)
        for (k = 0; k < 1024; k = k + 1) begin
            ra = { $random(seed), $random(seed), $random(seed), $random(seed) };
            rb = { $random(seed), $random(seed), $random(seed), $random(seed) };
            rold = { $random(seed), $random(seed), $random(seed), $random(seed) };
            // Ensure upper 64 bits are non-zero poison
            if (ra[127:64] == 64'b0) ra[127:64] = 64'hdeadbeef_cafebabe;
            if (rb[127:64] == 64'b0) rb[127:64] = 64'h13579bdf_2468ace0;
            if (rold[127:32] == 96'b0) rold[127:32] = 96'hfeedface_cafebeef_12345678;
            check_case(ra, rb, rold, k[0], "random");
        end

        $display("===== TB_VDOT_UNITS SUMMARY (7 VARIANTS) =====");
        $display("PASS=%0d FAIL=%0d", pass_cnt, fail_cnt);
        if (fail_cnt == 0) begin
            $display("TB_VDOT_UNITS_ALL_PASS");
            $finish;
        end else begin
            $display("TB_VDOT_UNITS_FAIL");
            $fatal(1);
        end
    end
endmodule

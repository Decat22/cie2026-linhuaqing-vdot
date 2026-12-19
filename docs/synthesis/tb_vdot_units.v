`timescale 1ns/1ps

// CIE2026 — Functional & 2-stage pipeline equivalence testbench
// Verifies vdot_unit (balanced tree), baseline_unit (serial chain),
// and vdot_unit_pipe2 (2-stage balanced pipeline + operand gating)
// against a golden signed INT8 dot-product model.
module tb_vdot_units;
    reg                 clk = 1'b0;
    reg                 rst_n = 1'b0;
    reg                 in_is_vdot = 1'b0;
    reg  signed [127:0] vs1 = 128'sd0;
    reg  signed [127:0] vs2 = 128'sd0;

    wire [127:0] vd_tree;
    wire [127:0] vd_base;
    wire [127:0] vd_pipe2;

    always #5 clk = ~clk;

    vdot_unit u_tree (
        .vs1(vs1),
        .vs2(vs2),
        .vd (vd_tree)
    );

    baseline_unit u_base (
        .vs1(vs1),
        .vs2(vs2),
        .vd (vd_base)
    );

    vdot_unit_pipe2 u_pipe2 (
        .clk       (clk),
        .rst_n     (rst_n),
        .in_is_vdot(in_is_vdot),
        .vs1       (vs1),
        .vs2       (vs2),
        .vd        (vd_pipe2)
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
        input [127:0] label;
        reg signed [31:0] exp32;
        reg [127:0] exp128;
        reg comb_ok;
        begin
            @(negedge clk);
            vs1 = a;
            vs2 = b;
            in_is_vdot = 1'b1;
            #1;
            exp32  = golden_vdot(a, b);
            exp128 = {96'b0, exp32};

            comb_ok = (vd_tree === exp128 && vd_base === exp128);
            if (!comb_ok) begin
                $display("FAIL [COMB] %0s: exp=%h tree=%h base=%h",
                         label, exp128, vd_tree, vd_base);
                fail_cnt = fail_cnt + 1;
            end

            // Stage 0 -> Stage 1 (rising edge 1)
            @(posedge clk);
            // Deassert in_is_vdot and inject junk operands on next cycle
            // to verify operand isolation & pipeline hold
            @(negedge clk);
            in_is_vdot = 1'b0;
            vs1 = 128'hdead_beef_cafe_babe_7f7f_7f7f_8080_8080;
            vs2 = 128'h1234_5678_9abc_def0_8080_8080_7f7f_7f7f;

            // Stage 1 -> Output (rising edge 2 = exact CertainLatency(2))
            @(posedge clk);
            #1;
            if (vd_pipe2 !== exp128) begin
                $display("FAIL [PIPE2] %0s: exp=%h pipe2=%h",
                         label, exp128, vd_pipe2);
                fail_cnt = fail_cnt + 1;
            end else if (comb_ok) begin
                pass_cnt = pass_cnt + 1;
            end
        end
    endtask

    integer k;
    reg [127:0] ra, rb;

    initial begin
        rst_n = 1'b0;
        repeat (2) @(posedge clk);
        rst_n = 1'b1;

        // 1. Official directed cases (including upper-half poison)
        // Positive: [1,2,3,4,0,0,0,0] . [2,3,4,5,0,0,0,0] = 2+6+12+20 = 40 (and 1..8 . 1..1 = 36)
        check_case(
            128'h5566_7788_99aa_bbcc_0807_0605_0403_0201,
            128'h1122_3344_5566_7788_0101_0101_0101_0101,
            "positive_36"
        );
        // Negative: [1..8] . [-1..-1] = -36
        check_case(
            128'haabb_ccdd_eeff_1234_0807_0605_0403_0201,
            128'hfedc_ba98_7654_3210_ffff_ffff_ffff_ffff,
            "negative_m36"
        );
        // Max positive: 8 * (-128) * (-128) = +131072 (0x00020000)
        check_case(
            128'h7f7f_7f7f_7f7f_7f7f_8080_8080_8080_8080,
            128'h7f7f_7f7f_7f7f_7f7f_8080_8080_8080_8080,
            "max_pos_131072"
        );
        // Max negative: 8 * (-128) * (127) = -130048 (0xfffe0400)
        check_case(
            128'h0102_0304_0506_0708_8080_8080_8080_8080,
            128'h8182_8384_8586_8788_7f7f_7f7f_7f7f_7f7f,
            "max_neg_m130048"
        );
        // Official mixed + upper-half poison = 127
        check_case(
            128'h6665_6463_584d_4237_807f_0080_7f00_807f,
            128'h9a9b_9c9d_a8b3_bec9_0000_80ff_ff7f_0102,
            "mixed_poison_127"
        );
        // All zeros in low 8 bytes, non-zero in high 8 bytes = 0
        check_case(
            128'hffff_ffff_ffff_ffff_0000_0000_0000_0000,
            128'h7f7f_7f7f_7f7f_7f7f_0000_0000_0000_0000,
            "zero_with_poison"
        );

        // 2. 1024 randomized signed INT8 vectors with non-zero upper poison
        for (k = 0; k < 1024; k = k + 1) begin
            ra = { $random(seed), $random(seed), $random(seed), $random(seed) };
            rb = { $random(seed), $random(seed), $random(seed), $random(seed) };
            // Ensure upper 64 bits are non-zero poison
            if (ra[127:64] == 64'b0) ra[127:64] = 64'hdeadbeef_cafebabe;
            if (rb[127:64] == 64'b0) rb[127:64] = 64'h13579bdf_2468ace0;
            check_case(ra, rb, "random");
        end

        $display("===== TB_VDOT_UNITS SUMMARY =====");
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

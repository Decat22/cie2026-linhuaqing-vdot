`timescale 1ns/1ps

module tb_vdot_v2;
    reg clk = 1'b0;
    reg rst_n = 1'b0;
    reg in_is_vdot = 1'b0;
    reg in_is_vdotacc = 1'b0;
    reg in_is_vdot16 = 1'b0;
    reg signed [127:0] vs1 = 128'sd0;
    reg signed [127:0] vs2 = 128'sd0;
    reg [127:0] old_vd = 128'd0;

    wire [127:0] vd_opt8;
    wire [127:0] vd_16_cut6;
    wire [127:0] vd_16_cut4;

    always #5 clk = ~clk;

    vdot_acc_csa_pipe2_opt u_opt8 (
        .clk(clk), .rst_n(rst_n),
        .in_is_vdot(in_is_vdot), .in_is_vdotacc(in_is_vdotacc),
        .vs1(vs1), .vs2(vs2), .old_vd(old_vd), .vd(vd_opt8)
    );

    vdot16_acc_csa_pipe2_cut6 u_16_cut6 (
        .clk(clk), .rst_n(rst_n),
        .in_is_vdot(in_is_vdot), .in_is_vdotacc(in_is_vdotacc), .in_is_vdot16(in_is_vdot16),
        .vs1(vs1), .vs2(vs2), .old_vd(old_vd), .vd(vd_16_cut6)
    );

    vdot16_acc_csa_pipe2 u_16_cut4 (
        .clk(clk), .rst_n(rst_n),
        .in_is_vdot(in_is_vdot), .in_is_vdotacc(in_is_vdotacc), .in_is_vdot16(in_is_vdot16),
        .vs1(vs1), .vs2(vs2), .old_vd(old_vd), .vd(vd_16_cut4)
    );

    integer pass_cnt = 0;
    integer fail_cnt = 0;
    integer seed = 32'h20261222;

    function signed [31:0] golden_dot;
        input [127:0] a;
        input [127:0] b;
        input integer terms;
        integer i;
        reg signed [7:0] ai, bi;
        reg signed [31:0] acc;
        begin
            acc = 32'sd0;
            for (i = 0; i < terms; i = i + 1) begin
                ai = a[8*i +: 8];
                bi = b[8*i +: 8];
                acc = acc + (ai * bi);
            end
            golden_dot = acc;
        end
    endfunction

    task check_case;
        input [127:0] a;
        input [127:0] b;
        input [127:0] oldv;
        input is_acc;
        input is_16;
        reg [31:0] exp8, exp16;
        reg [127:0] exp8_128, exp16_128;
        reg [127:0] exp_sel;
        begin
            @(negedge clk);
            vs1 = a;
            vs2 = b;
            old_vd = oldv;
            in_is_vdot = 1'b1;
            in_is_vdotacc = is_acc;
            in_is_vdot16 = is_16;

            exp8 = golden_dot(a, b, 8) + (is_acc ? oldv[31:0] : 32'd0);
            exp16 = golden_dot(a, b, is_16 ? 16 : 8) + (is_acc ? oldv[31:0] : 32'd0);
            exp8_128 = {96'b0, exp8};
            exp16_128 = {96'b0, exp16};

            @(posedge clk);
            @(negedge clk);
            in_is_vdot = 1'b0;
            in_is_vdotacc = ~is_acc;
            in_is_vdot16 = ~is_16;
            vs1 = 128'hdead_beef_cafe_babe_7f7f_7f7f_8080_8080;
            vs2 = 128'h1234_5678_9abc_def0_8080_8080_7f7f_7f7f;
            old_vd = 128'hffff_ffff_ffff_ffff_ffff_ffff_ffff_ffff;

            @(posedge clk);
            #1;
            if ((!is_16 && vd_opt8 !== exp8_128) ||
                (vd_16_cut6 !== exp16_128) ||
                (vd_16_cut4 !== exp16_128)) begin
                $display("FAIL acc=%b is16=%b: exp8=%h exp16=%h opt8=%h cut6=%h cut4=%h",
                         is_acc, is_16, exp8_128, exp16_128, vd_opt8, vd_16_cut6, vd_16_cut4);
                fail_cnt = fail_cnt + 1;
            end else begin
                pass_cnt = pass_cnt + 1;
            end

            // Check hold when in_is_vdot=0
            @(posedge clk);
            #1;
            if ((!is_16 && vd_opt8 !== exp8_128) ||
                (vd_16_cut6 !== exp16_128) ||
                (vd_16_cut4 !== exp16_128)) begin
                $display("FAIL HOLD acc=%b is16=%b", is_acc, is_16);
                fail_cnt = fail_cnt + 1;
            end else begin
                pass_cnt = pass_cnt + 1;
            end
        end
    endtask

    integer k;
    reg [127:0] ra, rb, ro;

    initial begin
        rst_n = 1'b0;
        repeat (3) @(posedge clk);
        @(negedge clk);
        rst_n = 1'b1;

        // Directed corners (8-term and 16-term, with/without acc, wrap-around)
        check_case(128'h8080_8080_8080_8080_8080_8080_8080_8080, 128'h8080_8080_8080_8080_8080_8080_8080_8080, 128'd0, 1'b0, 1'b0);
        check_case(128'h8080_8080_8080_8080_8080_8080_8080_8080, 128'h8080_8080_8080_8080_8080_8080_8080_8080, 128'd0, 1'b0, 1'b1);
        check_case(128'h8080_8080_8080_8080_8080_8080_8080_8080, 128'h7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f, 128'hffff_ff00, 1'b1, 1'b1);
        check_case(128'h7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f, 128'h7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f, 128'hffff_ffff, 1'b1, 1'b0);
        check_case(128'h7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f, 128'h7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f_7f7f, 128'hffff_ffff, 1'b1, 1'b1);
        check_case(128'h0, 128'h0, 128'h1234_5678, 1'b1, 1'b1);
        check_case(128'h0, 128'h0, 128'h1234_5678, 1'b1, 1'b0);

        for (k = 0; k < 2000; k = k + 1) begin
            ra = {$random(seed), $random(seed), $random(seed), $random(seed)};
            rb = {$random(seed), $random(seed), $random(seed), $random(seed)};
            ro = {$random(seed), $random(seed), $random(seed), $random(seed)};
            check_case(ra, rb, ro, k[0], k[1]);
        end

        $display("TB_VDOT_V2_SUMMARY PASS=%0d FAIL=%0d", pass_cnt, fail_cnt);
        if (fail_cnt != 0) $fatal(1);
        $finish;
    end
endmodule

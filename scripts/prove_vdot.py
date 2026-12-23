"""Arithmetic and three-cycle proofs for the unified 8/16-lane datapath."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import sys

from vdot_formal import SYN, DUT, audit, cec, cut_pipeline


def self_test(source):
    audit(source)
    # Corrupt an actual carry input in each stage, leaving both XORs intact.
    for start in (0, source.index("reg s1_is_vdot;")):
        match = re.search(r"wire n_\d+ = \((\S+) & \S+\) \| \(\S+ & (\S+)\);", source[start:])
        assert match
        a, b = match.span(2)
        mutant = source[:start+a] + match[1] + source[start+b:]
        try:
            audit(mutant)
        except AssertionError:
            continue
        raise RuntimeError(f"undetected corrupt FA: {match[0]}")
    print("PROOF_2_MUTATION_SELF_TEST=PASS")


def combinational(source):
    # Bypass only the cut registers. Preserve the output, gating and old_vd cone.
    bus, = re.findall(r"s1_bus\s*<=\s*(\{.*\});", source)
    hi, = re.findall(r"acc_hi_s1\s*<=\s*(.*);", source)
    return ("module comb(input in_is_vdotacc, in_is_vdot16, input [127:0] vs1, vs2, old_vd,"
            " output [127:0] vd);\n    wire in_is_vdot = 1'b1;\n"
            + source[source.index("    wire [31:0] acc_in"):source.index("    reg s1_is_vdot;")]
            + f"    wire [63:0] s1_bus = {bus};\n    wire [11:0] acc_hi_s1 = {hi};\n"
            + source[source.index("    wire n_", source.index("acc_hi_s1 <=")):source.index("    reg [31:0] sum32_s2;")]
            + "    wire [31:0] sum32_s2 = sum32;\n" + source[source.index("    assign vd"):])


def lane_proof(work, lanes, lane):
    # The layer-wise DAG proof makes the partial products additive. Isolate
    # each signed product and the full accumulator as independent summands.
    name = f"p{lanes}_{lane}"
    zero = lane == "acc"
    ports = "(input signed [7:0] a,b, input [63:0] u,v, input [127:0] old, input acc, output [127:0] vd);"
    def operand(value, poison):
        low = f"{lanes*8}'d0" if zero else f"({{{lanes*8-8}'d0,{value}}} << {8*lane})"
        return low if lanes == 16 else "{" + poison + "," + low + "}"

    args = f".vs1({operand('a','u')}), .vs2({operand('b','v')}), .old_vd(old), .vd(vd)"
    args += ", .in_is_vdotacc(" + ("acc" if zero else "1'b0") + ")"
    files = ["comb.v", name + ".v"]
    if lanes == 8:
        files.append("vdot_acc_csa_comb.v")
        ref = f"vdot_acc_csa_comb old_dut({args});"
    elif zero:
        ref = "assign vd = acc ? {96'b0,old[31:0]} : 128'b0;"
    else:
        ref = "wire signed [31:0] product = a*b; assign vd = {96'b0,product};"
    (work / (name + ".v")).write_text(f"""
module {name}_gold{ports}
    {ref}
endmodule
module {name}_gate{ports}
    comb dut(.in_is_vdot16(1'b{int(lanes==16)}), {args});
endmodule
""")
    cec(work, files, name + "_gold", name + "_gate")


def unroll(work, v2):
    name = f"seq{v2}"
    ports = """(input [127:0] a1,b1,o1,a2,b2,o2,a3,b3,o3,
        input m1,m2,m3,k1,k2,k3,v3, input [63:0] bus0, input [11:0] hi0,
        input [31:0] s0, output [127:0] y1,y2,y3, output [2:0] valid);"""
    steps = []
    for i, valid in enumerate(["1'b1", f"1'b{v2}", "v3"], 1):
        steps.append(f"""
    wire [63:0] bus{i}; wire [11:0] hi{i}; wire [31:0] s{i}; wire val{i};
    v_step cycle{i}(.clk(1'b0), .rst_n(1'b1), .in_is_vdot({valid}),
        .in_is_vdot16(m{i}), .in_is_vdotacc(k{i}), .vs1(a{i}), .vs2(b{i}), .old_vd(o{i}),
        .q_s1_bus(bus{i-1}), .q_acc_hi_s1(hi{i-1}), .q_s1_is_vdot(val{i-1}), .q_sum32_s2(s{i-1}),
        .d_s1_bus(bus{i}), .d_acc_hi_s1(hi{i}), .d_s1_is_vdot(val{i}), .d_sum32_s2(s{i}));""")
    (work / (name + ".v")).write_text(f"""
module {name}_gate{ports}
    wire val0 = 1'b0;
    {''.join(steps)}
    // Read through the real writeback cone with the state after each edge.
    v_step read1(.q_sum32_s2(s1), .vd(y1));
    v_step read2(.q_sum32_s2(s2), .vd(y2));
    v_step read3(.q_sum32_s2(s3), .vd(y3));
    assign valid = {{val3,val2,val1}};
endmodule
module {name}_gold{ports}
    assign y1 = {{96'b0,s0}};
    assign valid = {{v3,1'b{v2},1'b1}};
    comb first(k1,m1,a1,b1,o1,y2);
    wire [127:0] next_result;
    comb second(k2,m2,a2,b2,o2,next_result);
    assign y3 = 1'b{v2} ? next_result : y2;
endmodule
""")
    cec(work, ["comb.v", "v_step.v", name + ".v"], name+"_gold", name+"_gate")


def main(work):
    source = (SYN / (DUT + ".v")).read_text()
    if not __debug__:
        raise RuntimeError("Assertions are required for the DAG proof")
    if "--self-test" in sys.argv:
        return self_test(source)
    (work / "cpa.v").write_text(audit(source))
    print("PROOF_2_DAG_BIT_WEIGHT_CONSERVATION=PASS")
    cec(work, ["cpa.v"], "cpa_gold", "cpa_gate")
    print("PROOF_3_SPLIT_CPA_CARRY_SELECT_ABC_CEC=PASS")
    (work / "comb.v").write_text(combinational(source))
    shutil.copy(SYN / "vdot_acc_csa_comb.v", work)
    with ThreadPoolExecutor(max_workers=int(os.environ.get("FORMAL_JOBS", 4))) as pool:
        jobs = [pool.submit(lane_proof, work, n, i) for n in (16, 8) for i in ("acc", *range(n))]
        for job in jobs:
            job.result()
    print("PROOF_4_TOP_16LANE_AND_8TERM_COMPAT_ABC_CEC=PASS")
    (work / (DUT+".v")).write_text(source)
    cut_pipeline(work)
    for v2 in (0, 1):
        unroll(work, v2)
    print("PROOF_5_SEQ_2STAGE_PIPELINE_HOLD_ABC_CEC=PASS")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

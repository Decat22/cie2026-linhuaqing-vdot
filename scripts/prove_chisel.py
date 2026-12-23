"""Cut the two implementations at identical register boundaries and compare."""
import re
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from vdot_formal import SYN, DUT, cec, cut_pipeline


def blackboxes(source):
    widths = dict(io_in_fuOpType=9, io_in_vsew=2, io_out_vs1Type=4, io_out_vs2Type=4,
                  io_inVecData=128, io_info_uopIdx=6, io_info_vxrm=2,
                  io_srcType_0=4, io_srcType_1=4, io_vs1=64, io_vs2=64, io_oldVd=64,
                  io_vd=64, io_vxsat=8, io_in_vd=128, io_in_oldVd=128, io_in_mask=128,
                  io_in_info_vl=8, io_in_info_vstart=8, io_in_info_eew=2, io_in_info_vdIdx=3,
                  io_out_vd=128, io_out_active=16)
    for module in ("VIMacSrcTypeModule", "VecDataSplitModule", "VIMac64b", "Mgu"):
        instances = re.findall(rf"\b{module}\s+\w+\s*\((.*?)\);", source, re.S)
        assert instances, module
        ports = []
        for pin in sorted(set(re.findall(r"\.(\w+)\s*\(", "\n".join(instances)))):
            output = pin.startswith("io_out") or pin in ("io_vd", "io_vxsat")
            vec = re.match(r"io_outVec(\d+)b_", pin)
            width = int(vec[1]) if vec else widths.get(pin, 1)
            ports.append(f"{'output' if output else 'input'} [{width-1}:0] {pin}")
        yield f"(* blackbox *) module {module}({', '.join(ports)}); endmodule\n"


def wrapper(op):
    # VDotType.isVDot compares bits [8:2] with 7'h38.
    return f"""module wrapped(input clk, rst_n, in_is_vdot, in_is_vdot16, in_is_vdotacc,
        input [127:0] vs1,vs2,old_vd, output [127:0] vd);
    VIMacU dut(.clock(clk), .reset(~rst_n), .io_in_valid(in_is_vdot),
        .io_in_bits_ctrl_fuOpType({{7'h38,in_is_vdot16,in_is_vdotacc}}),
        .io_in_bits_ctrlPipe_2_fuOpType(9'b{op}), .io_out_ready(1'b1),
        .io_in_bits_data_src_0(vs1), .io_in_bits_data_src_1(vs2),
        .io_in_bits_data_src_2(old_vd), .io_out_bits_res_data(vd));
endmodule
"""


def cone(step, label, width, signals):
    return f"""module {step}_{label}(
    input rst_n, valid, acc, wide, input [127:0] a,b,old,
    input [63:0] bus, input [11:0] hi, input [31:0] sum, input s1,
    output [{width-1}:0] result);
    wire [63:0] raw_bus; wire [11:0] raw_hi; wire [31:0] raw_sum;
    wire en_bus, en_hi, en_sum, nxt; wire [127:0] vd;
    {step} u(.clk(1'b0), .rst_n(rst_n), .in_is_vdot(valid), .in_is_vdotacc(acc),
        .in_is_vdot16(wide), .vs1(a), .vs2(b), .old_vd(old),
        .q_s1_bus(bus), .q_acc_hi_s1(hi), .q_sum32_s2(sum), .q_s1_is_vdot(s1),
        .raw_s1_bus(raw_bus), .raw_acc_hi_s1(raw_hi), .raw_sum32_s2(raw_sum),
        .en_s1_bus(en_bus), .en_acc_hi_s1(en_hi), .en_sum32_s2(en_sum),
        .d_s1_is_vdot(nxt), .vd(vd));
    assign result = {{{signals}}};
endmodule
"""


def prove(work):
    if not __debug__:
        raise RuntimeError("Netlist assertions must be enabled")
    for file in ("VIMacU_chisel.sv", DUT+".v"):
        shutil.copy(SYN / file, work)
    (work / "blackboxes.v").write_text("".join(blackboxes((work / "VIMacU_chisel.sv").read_text())))
    if "--self-test" in sys.argv:
        (work / "wrapper.v").write_text(wrapper("111000000"))
        try:
            cut_pipeline(work, "wrapped", True)
        except AssertionError as error:
            if "live black box" not in str(error):
                raise
            print("NON_VDOT_MGU_NEGATIVE_CONTROL=PASS")
        else:
            raise AssertionError("non-VDot writeback opcode did not select MGU")
    (work / "wrapper.v").write_text(wrapper("011100000"))
    steps = [cut_pipeline(work), cut_pipeline(work, "wrapped", True)]
    for name, width, signals in (("stage0", 76, "raw_hi,raw_bus"),
                                 ("stage1", 32, "raw_sum"),
                                 ("control", 132, "nxt,en_bus,en_hi,en_sum,vd")):
        (work / "check.v").write_text("".join(cone(s, name, width, signals) for s in steps))
        cec(work, ["v_step.v", "xs_step.v", "check.v"], *(s+"_"+name for s in steps))
        print(f"CHISEL_{name.upper()}_ABC_CEC=PASS")
    print("CHISEL_VDOT_EQUIV=PASS")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        prove(Path(directory))

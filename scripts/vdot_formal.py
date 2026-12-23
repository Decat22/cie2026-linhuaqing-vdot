"""Netlist checks shared by the two VDot formal drivers."""
import json
import re
import subprocess
from pathlib import Path

SYN = Path(__file__).resolve().parents[1] / "docs/synthesis"
DUT = "vdot16_acc_csa_pipe2"


def yosys(work, script):
    subprocess.run(["yosys", "-q", "-s", "-"], input=script, cwd=work, text=True, check=True)


def cec(work, files, gold, gate):
    script = ""
    for top in (gold, gate):
        script += f"""
read_verilog -sv {' '.join(files)}
hierarchy -check -top {top}
proc; flatten; opt -full; techmap; opt -full
check -assert
write_blif {top}.blif
design -reset
"""
    yosys(work, script)
    compare_blif(work, gold, gate)


def compare_blif(work, gold, gate):
    result = subprocess.check_output(["yosys-abc", "-c", f"cec {gold}.blif {gate}.blif"],
                                     text=True, cwd=work, stderr=subprocess.STDOUT)
    if not re.search(r"^Networks are equivalent\b", result, re.M):
        raise AssertionError(f"{gold} vs {gate}\n{result}")


def cut_pipeline(work, top=DUT, chisel=False):
    """Break Q/D at the actual four posedge registers before opt_dff folds constants.

    Keep the complete feedback muxes for time unrolling. Also expose their B
    and S pins so the stage and control CECs can be run independently.
    """
    src = "blackboxes.v VIMacU_chisel.sv wrapper.v" if chisel else DUT + ".v"
    yosys(work, f"""
read_verilog -sv -DSYNTHESIS {src}
hierarchy -check -top {top}
proc; flatten; opt_expr; opt_clean
write_json {top}.json
""")
    design = json.loads((work / f"{top}.json").read_text())
    mod = design["modules"][top]
    cells = mod["cells"]
    for cell in cells.values():
        assert cell["type"].startswith("$"), f"live black box: {cell['type']}"
    names = ["s1_bus", "acc_hi_s1", "sum32_s2", "s1_is_vdot"]
    nets = ["dut.vdotS1Bus", "dut.vdotAccHiS1", "dut.vdotSum32S2", "dut.s1IsVDot"] if chisel else names

    def port(name, direction, bits):
        assert name not in mod["ports"] and all(isinstance(b, int) or b in ("0", "1") for b in bits)
        mod["ports"][name] = dict(direction=direction, bits=bits)
        mod["netnames"][name] = dict(hide_name=0, bits=bits, attributes={})

    for name, net, width in zip(names, nets, (64, 12, 32, 1)):
        bits = mod["netnames"][net]["bits"]
        assert len(bits) == width
        key, = [key for key, cell in cells.items() if cell["connections"].get("Q") == bits]
        cell = cells.pop(key)
        pins, params = cell["connections"], cell["parameters"]
        assert int(params["CLK_POLARITY"], 2) == 1 and pins["CLK"] == mod["ports"]["clk"]["bits"]
        port("q_" + name, "input", bits)
        if cell["type"] == "$adff":
            # Sample the asynchronous Chisel reset at the clock edge.
            assert name == "s1_is_vdot" and int(params["ARST_VALUE"], 2) == 0
            pins = dict(A=pins["D"], B=["0"], S=pins["ARST"], Y=[max(
                bit for n in mod["netnames"].values() for bit in n["bits"] if isinstance(bit, int)
            ) + 1])
            if not int(params["ARST_POLARITY"], 2):
                pins["A"], pins["B"] = pins["B"], pins["A"]
            cells[key] = dict(type="$mux", hide_name=1, parameters={"WIDTH": "0"*31+"1"},
                              attributes={}, connections=pins,
                              port_directions=dict(A="input", B="input", S="input", Y="output"))
            port("d_" + name, "output", pins["Y"])
        else:
            assert cell["type"] == "$dff"
            port("d_" + name, "output", pins["D"])
            if name != "s1_is_vdot":
                mux, = [c["connections"] for c in cells.values() if c["type"] == "$mux"
                        and c["connections"]["Y"] == pins["D"]]
                assert mux["A"] == bits, f"missing hold path for {name}"
                port("raw_" + name, "output", mux["B"])
                port("en_" + name, "output", mux["S"])
    assert not any("dff" in c["type"] or "latch" in c["type"] for c in cells.values())
    cut = "xs_step" if chisel else "v_step"
    (work / f"{cut}.json").write_text(json.dumps({"modules": {cut: mod}}))
    yosys(work, f"read_json {cut}.json; check -assert; write_verilog -noattr {cut}.v")
    return cut


def audit(source):
    """Partition the generated netlist into partial products, adders and CPA."""
    def one(pattern):
        value, = re.findall(pattern, source)
        return value.strip()

    def concat(pattern):
        return [v.strip() for v in one(pattern).split(",")][::-1]

    assert one(r"wire en16 = (.*);") == "in_is_vdot & in_is_vdot16"
    assert one(r"wire \[31:0\] acc_in = (.*);") == "(in_is_vdot & in_is_vdotacc) ? old_vd[31:0] : 32'b0"
    assert one(r"acc_hi_s1\s*<=\s*(.*);") == "acc_in[31:20]"
    for lane in range(16):
        en = "in_is_vdot" if lane < 8 else "en16"
        for ab, vs in (("a", "vs1"), ("b", "vs2")):
            assert one(rf"wire \[7:0\] {ab}_{lane} = (.*);") == (
                f"{en} ? {vs}[{8*lane+7}:{8*lane}] : 8'b0")
    bus = concat(r"s1_bus\s*<=\s*\{(.*)\};")
    sums = concat(r"wire \[31:0\] sum32 = \{(.*)\};")
    assert len(bus) == 64 and len(sums) == 21 and sums[-1] == "sum_hi"
    carry = one(r"wire c_csa_w = (.*);")
    nodes = re.findall(r"wire (n_\d+) = (.*);", source)
    expr = dict(nodes)
    assert len(nodes) == len(expr)
    p0 = [sums[4]] + [expr[s].split(" ^ ")[0] for s in sums[5:20]]
    cpa_at = [name for name, _ in nodes].index(p0[0])
    s0_end = len(re.findall(r"wire n_\d+ =", source.split("reg s1_is_vdot;")[0]))
    assert 1024 < s0_end < cpa_at
    live = {f"acc_in[{w}]": w for w in range(20)}
    products = set()
    for name, rhs in nodes[:1024]:
        match = re.fullmatch(r"(~\()?a_(\d+)\[(\d)\] & b_(\d+)\[(\d)\](\))?", rhs)
        assert match, (name, rhs)
        inv, m, i, n, j, close = match.groups()
        m, i, n, j = map(int, (m, i, n, j))
        assert m == n < 16 and max(i, j) < 8
        assert bool(inv) == bool(close) == ((i == 7) != (j == 7))
        products.add((m, i, j))
        live[name] = i + j
    assert len(products) == 1024
    bias = 0

    def consume(wire, weight):
        nonlocal bias
        if wire == "1'b1":
            bias += 1 << weight
        else:
            assert wire in live, f"reused or undefined input {wire}"
            actual = live.pop(wire)
            assert actual == weight, (wire, actual, weight)

    def adders(start, stop):
        fa = ha = 0
        while start < stop:
            t, xor = nodes[start]
            ab = xor.split(" ^ ")
            assert len(ab) == 2, (t, xor)
            a, b = ab
            s, rhs = nodes[start + 1]
            if rhs.startswith(t + " ^ "):
                c = rhs[len(t + " ^ "):]
                co, carry_rhs = nodes[start + 2]
                assert carry_rhs == f"({a} & {b}) | ({t} & {c})", (co, carry_rhs)
                ab.append(c)
                start += 3
                fa += 1
            else:
                assert rhs == f"{a} & {b}", (s, rhs)
                co, s = s, t
                start += 2
                ha += 1
            weights = {live[v] for v in ab if v in live}
            assert len(weights) == 1, (ab, weights)
            w = weights.pop()
            for v in ab:
                consume(v, w)
            live[s], live[co] = w, w + 1
        assert start == stop
        return fa, ha

    s0 = adders(1024, s0_end)
    for i, v in enumerate(bus):
        # A literal crossing the cut is the bit-19 bias. Its weight is
        # independently checked again at the stage-1 consumer.
        w = 19 if v == "1'b1" else live.get(v)
        assert w is not None and w < 20
        consume(v, w)
        live[f"s1_bus[{i}]"] = w
    assert len(live) == len(bus)
    s1 = adders(s0_end, cpa_at)
    for i in range(4):
        consume(sums[i], i)
    xy = []
    for i, p in enumerate(p0):
        a, b = expr[p].split(" ^ ")
        consume(a, i + 4)
        consume(b, i + 4)
        xy.append((a, b))
    consume(carry, 20)
    assert len(live) == 0, live
    assert bias + (0xFFF << 20) == 0xFFF81000
    assert ((0xFFF81000 + 8*32512) & 0xFFFFFFFF) == 0xFFFC0800
    assert (0xFFF81000 + 16*32512) & 0xFFFFFFFF == 0
    print(f"DAG Stage0 FA/HA={s0}, Stage1 FA/HA={s1}, bus={len(bus)}, low_bias={bias:#x}")
    # Include the real prefix, both preselects, both increments and sum concat.
    tail = source[source.index(f"    wire {p0[0]} ="):source.index("    reg [31:0] sum32_s2;")]
    tail = tail.replace(f"wire c_csa_w = {carry};", "wire c_csa_w = c;")
    ports = "(input [15:0] x,y, input [11:0] acc_hi_s1, input c, input [3:0] lo, output [31:0] z);"
    wires = "\n".join(f"wire {v} = {side}[{i}];" for i, pair in enumerate(xy)
                      for side, v in zip("xy", pair))
    return f"""module cpa_gate{ports}
    wire [3:0] s1_bus = lo;
    {wires}
    {tail}
    assign z = sum32;
endmodule
module cpa_gold{ports}
    assign z = {{acc_hi_s1,x,lo}} + {{12'hfff,y,4'b0}} + {{11'b0,c,20'b0}};
endmodule
"""

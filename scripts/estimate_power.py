#!/usr/bin/env python3
"""Estimate pin switching and leakage from Nangate45 TT and Yosys stat."""
import argparse
import json
import re
from pathlib import Path

VDD = 1.1
FREQ_HZ = 1.0e9
ALPHA_COMB = 0.25
ALPHA_RANGE = (0.20, 0.35)
SYN = Path(__file__).resolve().parents[1] / "docs/synthesis"
TARGETS = ("baseline_unit", "vdot_unit_csa_pipe2", "vdot_acc_csa_pipe2", "vdot16_acc_csa_pipe2")
NUMBER = r"([0-9.eE+-]+)"


def blocks(text, name):
    """Yield named Liberty groups including nested timing tables."""
    head = re.compile(rf'\b{name}\s*\(\s*"?([\w.]+)"?\s*\)\s*\{{')
    tokens = re.compile(r'"(?:\\.|[^"\\])*"|[{}]', re.S)
    for group in head.finditer(text):
        depth = 1
        for mark in tokens.finditer(text, group.end()):
            if mark[0] == "{":
                depth += 1
            elif mark[0] == "}":
                depth -= 1
                if not depth:
                    yield group[1], text[group.end():mark.start()]
                    break
        else:
            raise ValueError(f"unterminated {name} {group[1]}")


def parse_liberty(lib_path: Path):
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", lib_path.read_text(), flags=re.S)
    unit = re.search(r"capacitive_load_unit\s*\(\s*"+NUMBER+r'\s*,\s*"?(\w+)', text)
    scale = float(unit[1]) * {"ff": 1, "pf": 1000}[unit[2].lower()] if unit else 1
    leakage = re.search(r'leakage_power_unit\s*:\s*"?'+NUMBER+r"(\w+)", text)
    leak_scale = float(leakage[1]) * {"nw": 1, "uw": 1000, "pw": .001}[leakage[2].lower()] if leakage else 1
    cells = {}
    for cname, body in blocks(text, "cell"):
        area = re.search(r"\barea\s*:\s*"+NUMBER+r"\s*;", body)
        leak = re.search(r"\bcell_leakage_power\s*:\s*"+NUMBER+r"\s*;", body)
        data, clock = [], []
        for name, pin in blocks(body, "pin"):
            if not re.search(r'\bdirection\s*:\s*"?input"?\s*;', pin):
                continue
            cap = re.search(r"(?<![a-zA-Z0-9_])capacitance\s*:\s*([0-9.eE+-]+)\s*;", pin)
            if cap:
                is_clock = re.search(r"\bclock\s*:\s*true\s*;", pin) or (
                    "DFF" in cname and name in {"CK", "CLK", "CP"})
                (clock if is_clock else data).append(float(cap[1]) * scale)
        cells[cname] = dict(area=float(area[1]) if area else 0.0,
                            leak_nw=float(leak[1])*leak_scale if leak else 0.0,
                            cin_ff=sum(data)/len(data) if data else 0.0,
                            clock_ff=sum(clock))
    return cells


def parse_yosys_cells(log_path: Path):
    text = log_path.read_text()
    stats = list(re.finditer(r"^\s*(\d+)\s+(?:[\d.eE+-]+\s+)?cells\s*$", text, re.M))
    if not stats:
        raise ValueError(f"no Yosys stat cell total in {log_path}")
    counts = {name: int(n) for n, name in re.findall(
        r"^\s*(\d+)\s+[\d.eE+-]+\s+([A-Za-z0-9_]+)\s*$", text[stats[-1].end():], re.M)}
    if not counts or sum(counts.values()) != int(stats[-1][1]):
        raise ValueError(f"incomplete cell breakdown in {log_path}")
    return counts


def analyze_module(name, counts, lib_cells, alpha=ALPHA_COMB, ops_per_cycle=1):
    def total(field):
        return sum(n * lib_cells[cell][field] for cell, n in counts.items())

    # One node per cell with estimated fanout 1.8 and 1.2 fF wire load.
    # CK has one charging transition per cycle. Exclude CK from data averages.
    node_ff = 1.8 * total("cin_ff") + 1.2 * sum(counts.values())
    mw_per_ff = VDD**2 * FREQ_HZ * 1e-12
    clock_mw = total("clock_ff") * mw_per_ff
    leak_uw = total("leak_nw") * 1e-3
    data_mw = alpha * node_ff * mw_per_ff
    total_mw = data_mw + clock_mw + leak_uw * 1e-3
    return dict(name=name, cells=sum(counts.values()), area=total("area"), leak_uw=leak_uw,
                data_mw=data_mw, clock_mw=clock_mw, dyn_mw=data_mw + clock_mw,
                total_mw=total_mw, pj_per_dot8=total_mw*1e9/FREQ_HZ/ops_per_cycle,
                total_range_mw=[a*node_ff*mw_per_ff + clock_mw + leak_uw*1e-3 for a in ALPHA_RANGE])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synth-dir", type=Path, default=SYN)
    parser.add_argument("--lib", type=Path)
    parser.add_argument("--fa-map", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    suffix = "_fa_lib.log" if args.fa_map else "_lib.log"
    counts = {name: parse_yosys_cells(args.synth_dir / (name + suffix)) for name in TARGETS}
    cells = parse_liberty(args.lib or args.synth_dir / "Nangate45_typ.lib")
    rows = [analyze_module(name, count, cells, ops_per_cycle=2 if name.startswith("vdot16") else 1)
            for name, count in counts.items()]
    if args.json:
        print(json.dumps(dict(vdd=VDD, hz=FREQ_HZ, alpha_comb=ALPHA_COMB, alpha_range=ALPHA_RANGE, rows=rows)))
        return
    print("Nangate45 TT 1.1 V, 1 GHz, alpha_comb=0.25 [0.20, 0.35], alpha_CK=1")
    print("module cells area_um2 leakage_uW data_mW clock_mW total_mW range_mW pJ/dot8")
    for r in rows:
        low, high = r["total_range_mw"]
        print(f"{r['name']} {r['cells']} {r['area']:.3f} {r['leak_uw']:.3f} "
              f"{r['data_mw']:.4f} {r['clock_mw']:.4f} {r['total_mw']:.4f} "
              f"[{low:.4f},{high:.4f}] {r['pj_per_dot8']:.4f}")


if __name__ == "__main__":
    main()

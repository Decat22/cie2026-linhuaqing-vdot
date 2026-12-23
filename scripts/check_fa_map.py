#!/usr/bin/env python3
"""Check the real mapped combinational cones, including every FF input."""
import json
import sys
from pathlib import Path

from vdot_formal import compare_blif, yosys


def cut(path, top):
    mod = json.loads(path.read_text())["modules"][top]
    boundary = []
    for name, cell in sorted(mod["cells"].items()):
        if not cell["type"].startswith("DFF"):
            continue
        del mod["cells"][name]
        index = len(boundary)
        boundary.append((name, cell["type"], sorted(cell["connections"])))
        for pin, bits in cell["connections"].items():
            if pin not in {"D", "CK", "RN", "SN", "Q", "QN"}:
                raise ValueError(f"Unknown FF pin {pin}")
            port = f"ff_{index}_{pin}"
            mod["ports"][port] = dict(direction="input" if pin in {"Q", "QN"} else "output", bits=bits)
            mod["netnames"][port] = dict(hide_name=0, bits=bits, attributes={})
    path.with_suffix(".cut.json").write_text(json.dumps({"modules": {top: mod}}))
    return boundary


def main(work, top):
    if cut(work/"before.json", top) != cut(work/"after.json", top):
        raise ValueError("Mapping changed the FF boundary")
    for design in ("before", "after"):
        yosys(work, f"""
read_json {design}.cut.json
read_liberty -ignore_miss_func -ignore_miss_dir -ignore_miss_data_latch cells.lib
hierarchy -check -top {top}
flatten; opt_clean; techmap; opt_clean
check -assert
select -assert-none t:*DFF* t:*LATCH* t:$fa
write_blif {design}.blif
""")
    compare_blif(work, "before", "after")
    print(f"{top} FA_MAP_ABC_CEC=PASS")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])

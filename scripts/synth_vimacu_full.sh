#!/usr/bin/env bash
# Compare two exported VIMacU hierarchies with the same library and ABC flow.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
lib="$ROOT/docs/synthesis/Nangate45_typ.lib"
rtl="${XIANG_SHAN_HOME:-}/build/rtl"
base="${BASELINE_XIANG_SHAN_HOME:-}/build/rtl"
out="$ROOT/docs/synthesis"
usage() {
    echo "Usage: $0 [--rtl XS/build/rtl] --baseline ORIG/build/rtl [--lib LIB] [--out DIR]"
    echo "Defaults use XIANG_SHAN_HOME and BASELINE_XIANG_SHAN_HOME respectively."
    echo "A single baseline VIMacU.sv can share the current export's four child modules."
}
while (($#)); do
    case $1 in
        --rtl) rtl=$2 ;;
        --baseline) base=$2 ;;
        --lib) lib=$2 ;;
        --out) out=$2 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
    shift 2
done
if [[ "$base" = /build/rtl && -f "$rtl/VIMacU_baseline.sv" ]]; then
    base="$rtl/VIMacU_baseline.sv"
fi
[[ -f "$lib" && -f "$rtl/VIMacU.sv" ]] || { echo "Missing $lib or $rtl/VIMacU.sv" >&2; exit 1; }
[[ -f "$base" || -f "$base/VIMacU.sv" ]] || { usage >&2; exit 2; }
work="$(mktemp -d)"
trap '/bin/rm -rf "$work"' EXIT
cp "$lib" "$work/cells.lib"
mkdir -p "$out"
for variant in baseline vdot16; do
    dir=$rtl
    top=$dir/VIMacU.sv
    if [[ $variant == baseline ]]; then
        if [[ -f "$base" ]]; then top=$base; else dir=$base; top=$dir/VIMacU.sv; fi
    fi
    # Only load reachable generated files. Yosys hierarchy rejects missing children.
    mkdir "$work/$variant"
    python3 - "$top" "$dir" "$work/$variant" <<'PY'
from pathlib import Path
import re
import shutil
import sys

top, root, work = map(Path, sys.argv[1:])
children = ("VIMacSrcTypeModule", "VecDataSplitModule", "VIMac64b", "Mgu")
pending = {"VIMacU": top, **{name: root/(name+".sv") for name in children}}
seen = set()
with (work/"sources.ys").open("w") as script:
    while pending:
        name, path = pending.popitem()
        if name in seen:
            continue
        seen.add(name)
        source = path.read_text()
        shutil.copy(path, work/(name+".sv"))
        print(f"read_verilog -sv -DSYNTHESIS {name}.sv", file=script)
        for dep in re.findall(r"^\s*(\w+)\s+(?:#\s*\(.*?\)\s*)?\w+\s*\(", source, re.M|re.S):
            if dep not in seen and (root/(dep+".sv")).is_file():
                pending.setdefault(dep, root/(dep+".sv"))
for suffix in ("*.svh", "*.vh"):
    for path in root.glob(suffix):
        shutil.copy(path, work)
PY
    (
        cd "$work/$variant"
        yosys -q -l "../VIMacU_${variant}_lib.log" -s - <<'EOF'
script sources.ys
hierarchy -check -top VIMacU
proc; flatten -noscopeinfo; opt; memory; opt
techmap; opt
check -assert
dfflibmap -liberty ../cells.lib
abc -liberty ../cells.lib
opt_clean
stat -liberty ../cells.lib
EOF
    )
done
PYTHONPATH="$ROOT/scripts${PYTHONPATH:+:$PYTHONPATH}" python3 - "$work" <<'PY' | tee "$work/VIMacU_area.txt"
import sys
from pathlib import Path
from estimate_power import parse_liberty, parse_yosys_cells

work = Path(sys.argv[1])
lib = parse_liberty(work/"cells.lib")
areas = []
for variant in ("baseline", "vdot16"):
    counts = parse_yosys_cells(work/f"VIMacU_{variant}_lib.log")
    area = sum(lib[name]["area"]*n for name,n in counts.items())
    areas.append(area)
    print(f"VIMacU_{variant}|cells={sum(counts.values())}|area_um2={area:.6f}")
delta = areas[1]-areas[0]
print(f"VIMacU_delta|area_um2={delta:.6f}|overhead_pct={100*delta/areas[0]:.3f}")
PY
cp "$work"/VIMacU_*_lib.log "$work"/VIMacU_area.txt "$out/"

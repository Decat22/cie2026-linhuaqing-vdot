#!/usr/bin/env bash
# run_synth_lib.sh [--fa-map] LIBERTY [MODULE ...]
# Keep &nf timing separate from the FA/HA area and leakage measurements.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
LIB=
FA=0
MODS=()
for arg in "$@"; do
    case "$arg" in
        --fa-map) FA=1 ;;
        -*) echo "Unknown option $arg" >&2; exit 2 ;;
        *) if [[ -z "$LIB" ]]; then LIB="$arg"; else MODS+=("$arg"); fi ;;
    esac
done
[[ -f "$LIB" ]] || { echo "Usage: $0 [--fa-map] LIBERTY [MODULE ...]" >&2; exit 2; }
if [[ ${#MODS[@]} -eq 0 ]]; then
    MODS=(baseline_unit vdot_unit vdot_unit_pipe2 vdot_unit_csa_comb vdot_unit_csa_pipe2
          vdot_acc_csa_comb vdot_acc_csa_pipe2 vdot_acc_csa_pipe2_opt
          vdot16_acc_csa_pipe2_cut6 vdot16_acc_csa_pipe2)
fi
OUT="${SYNTH_OUT:-$HERE}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
WORK="$(mktemp -d)"
trap '/bin/rm -rf "$WORK"' EXIT
cp "$LIB" "$WORK/cells.lib"
cp "$HERE/fa_ha_nangate45_map.v" "$WORK/"
YOSYS_BIN=yosys
if ! command -v yosys >/dev/null && [[ $FA == 0 ]]; then YOSYS_BIN=yowasp-yosys; fi
cd "$WORK"
for MOD in "${MODS[@]}"; do
    [[ "$MOD" =~ ^[a-zA-Z_][a-zA-Z_0-9]*$ && -f "$HERE/$MOD.v" ]] || {
        echo "Unknown module $MOD" >&2; exit 2; }
    cp "$HERE/$MOD.v" .
    cat > common.ys <<EOF
read_verilog $MOD.v
hierarchy -check -top $MOD
proc; flatten; opt; techmap; opt
dfflibmap -liberty cells.lib
EOF
    echo "Mapping $MOD"
    "$YOSYS_BIN" -q -l "${MOD}_lib.log" -s - <<'EOF'
script common.ys
abc -liberty cells.lib -script "+strash;&get -n;&fraig -x;&put;scorr;dc2;dretime;strash;&get -n;&dch -f;&nf;&put;stime -p"
opt_clean
stat -liberty cells.lib
EOF
    if [[ $FA == 1 ]]; then
        "$YOSYS_BIN" -q -l "${MOD}_fa_lib.log" -s - <<'EOF'
script common.ys
write_json before.json
extract_fa -fa
opt_clean
extract_fa -ha
opt_clean
techmap -map fa_ha_nangate45_map.v
select -assert-none t:$fa
opt_clean
abc -liberty cells.lib
opt_clean
stat -liberty cells.lib
write_json after.json
EOF
        python3 "$ROOT/scripts/check_fa_map.py" . "$MOD" | tee -a "${MOD}_fa_lib.log"
    fi
done
PYTHONPATH="$ROOT/scripts${PYTHONPATH:+:$PYTHONPATH}" python3 - "$FA" "$(basename "$LIB")" "${MODS[@]}" <<'PY' | tee SYNTHESIS_LIB_RESULT.txt
import re
import sys
from pathlib import Path
from estimate_power import parse_liberty, parse_yosys_cells

fa, lib, *mods = sys.argv[1:]
if fa == '1':
    library = parse_liberty(Path("cells.lib"))
for mod in mods:
    log = Path(f"{mod}_lib.log")
    text = log.read_text()
    cells = sum(parse_yosys_cells(log).values())
    area = re.findall(r"Chip area for module .*?:\s*([\d.]+)", text)[-1]
    delay = re.findall(r"ABC: WireLoad = .*Delay =\s*([\d.]+) ps", text)[-1]
    row = f"{mod}|lib={lib}|cells={cells}|area_um2={area}|delay_ps={delay}|fmax_mhz={1e6/float(delay):.1f}"
    if fa == '1':
        counts = parse_yosys_cells(Path(f"{mod}_fa_lib.log"))
        mapped = sum(library[k]["area"]*n for k, n in counts.items())
        leak = sum(library[k]["leak_nw"]*n for k, n in counts.items())/1000
        row += (f"|fa_cells={sum(counts.values())}|fa_area_um2={mapped:.6f}"
                f"|fa_leakage_uw={leak:.6f}|fa_cec=PASS")
    print(row)
PY
# Omit per-node extract_fa traces. Keep the mapped histogram and CEC verdict.
for log in ./*_lib.log; do
    case "$log" in
        *_fa_lib.log) sed -n '/Printing statistics/,$p' "$log" ;;
        *) cat "$log" ;;
    esac | sed 's/[[:space:]]*$//' > "$OUT/${log#./}"
done
cp SYNTHESIS_LIB_RESULT.txt "$OUT/"

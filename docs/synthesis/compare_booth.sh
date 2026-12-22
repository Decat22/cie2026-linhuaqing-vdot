#!/usr/bin/env bash
# Run all three mappings in a fresh directory, preserving the official logs.
set -euo pipefail
cd "$(dirname "$0")"
lib=${LIBERTY:-Nangate45_typ.lib}
out=$(mktemp -d /tmp/dcie-booth.XXXXXXXX)
echo "Output $out"
cp "$lib" "$out/cells.lib"
cp vdot_acc_csa_pipe2.v "$out/"
# Merge arithmetic before mapping so the digit sums use compressor trees.
sed '/^techmap$/i\
alumacc
' run_synth_lib.sh > "$out/run_synth_lib.sh"
grep -qx alumacc "$out/run_synth_lib.sh"
for lanes in 8 16; do
    sed "s/module vdot_booth #/module booth$lanes #/;s/parameter LANES = 8/parameter LANES = $lanes/" \
        vdot_booth.v > "$out/booth$lanes.v"
done
cd "$out"
yosys -V
bash run_synth_lib.sh cells.lib vdot_acc_csa_pipe2 booth8 booth16
test "$(grep -Ec 'area_um2=[0-9.]+\|delay_ps=[0-9.]+\|' SYNTHESIS_LIB_RESULT.txt)" = 3

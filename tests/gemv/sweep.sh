#!/usr/bin/env bash
# Build isolated AM images. Pass "timing" as the second argument for round two.
set -euo pipefail
out="${1:?provide a new output directory}"
mkdir "$out"
out="$(cd "$out" && pwd)"
cd "$(dirname "$0")"
: "${AM_HOME:?}" "${NOOP_HOME:?}" "${NEMU_HOME:?}"
source ../../scripts/xs_runtime.sh
xs_find_runtime
mode=${2:-loads}
case "$mode" in
    grouped) variants=(m2 m4 m8) ;;
    fine) variants=(b100 b200 b110 b210 b410 b401 b411) ;;
    rows) variants=(rows0 rows1 rows2 rows3 lag1 lag2 lag3) ;;
    loads) variants=(l0s0 l0s1 l1s0 l1s1 l2s0 l2s1 eight) ;;
    timing) variants=(p0s0 p1s0 p2s0 p0s1 p1s1 p0s2 p1s2) ;;
    direct) variants=(20261222 20261127 20261219) ;;
    *) echo "Expected loads, timing, direct, rows, fine or grouped" >&2; exit 2 ;;
esac
for variant in "${variants[@]}"; do
    dir="$out/$variant"
    mkdir "$dir"
    cp tile4.inc "$dir/"
    base=gemv.S
    if [[ "$mode" == grouped ]]; then
        base=schedule.S
        src=candidate.S
        cp schedule.inc "$dir/"
        { echo "#define GROUP_SIZE ${variant:1}"; cat grouped.S; } > "$dir/$src"
        sed -e 's/cie_gemv_tile4/cie_gemv_grouped/g' -e 's/cie_gemv_vdotacc/cie_gemv_schedule/g' compare.c > "$dir/compare.c"
    elif [[ "$mode" == fine ]]; then
        base=schedule.S
        src=candidate.S
        cp schedule.inc "$dir/"
        {
            echo "#define BATCH ${variant:1:1}"
            echo "#define PAIRED ${variant:2:1}"
            echo "#define EARLY ${variant:3:1}"
            cat fine.S
        } > "$dir/$src"
        sed -e 's/cie_gemv_tile4/cie_gemv_fine/g' -e 's/cie_gemv_vdotacc/cie_gemv_schedule/g' compare.c > "$dir/compare.c"
    elif [[ "$mode" == rows ]]; then
        base=schedule.S
        src=candidate.S
        cp schedule.inc "$dir/"
        if [[ "$variant" == rows* ]]; then
            candidate=cie_gemv_rows8
            { echo "#define PANEL_ORDER ${variant:4}"; cat rows8.S; } > "$dir/$src"
        else
            candidate=cie_gemv_lag
            {
                echo "#define HIGH_LAG ${variant:3}"
                echo "#define cie_gemv_schedule $candidate"
                cat schedule.S
            } > "$dir/$src"
        fi
        sed -e "s/cie_gemv_tile4/$candidate/g" -e 's/cie_gemv_vdotacc/cie_gemv_schedule/g' compare.c > "$dir/compare.c"
    elif [[ "$mode" == direct ]]; then
        src=schedule.S
        cp schedule.S schedule.inc "$dir/"
        {
            echo "#define INPUT_SEED $variant"
            sed 's/cie_gemv_tile4/cie_gemv_schedule/g' compare.c
        } > "$dir/compare.c"
    elif [[ "$mode" == timing ]]; then
        base=tile4.S
        src=schedule.S
        cp schedule.inc "$dir/"
        sed -e 's/cie_gemv_tile4/cie_gemv_schedule/g' -e 's/cie_gemv_vdotacc/cie_gemv_tile4/g' compare.c > "$dir/compare.c"
        {
            echo "#define SLIDE_PHASE ${variant:1:1}"
            echo "#define STORE_MODE ${variant:3:1}"
            cat "$src"
        } > "$dir/$src"
    elif [[ "$variant" == eight ]]; then
        src=tile8.S
        cp "$src" "$dir/"
        sed 's/cie_gemv_tile4/cie_gemv_tile8/g' compare.c > "$dir/compare.c"
    else
        src=tile4.S
        cp compare.c "$dir/"
        {
            echo "#define LOAD_ROWS ${variant:1:1}"
            echo "#define SEG_STORE ${variant:3:1}"
            cat "$src"
        } > "$dir/$src"
    fi
    cp "$base" "$dir/"
    sed "s/^SRCS = .*/SRCS = compare.c $base $src/" Makefile > "$dir/Makefile"
    xs_build "$dir" Makefile > "$dir/build.log" 2>&1
done
mkdir "$out/edge"
cp edge.c schedule.S schedule.inc vdot16_gemv.S Makefile.edge "$out/edge/"
xs_build "$out/edge" Makefile.edge > "$out/edge/build.log" 2>&1
jobs=()
pids=()
for variant in "${variants[@]}" edge; do
    dir="$out/$variant"
    bin="$dir/build/cie2026-vdot-gemv-riscv64-xs.bin"
    if [[ "$variant" == edge ]]; then bin="$dir/build/gemv-edge-riscv64-xs.bin"; fi
    if [[ -n "${EMU_T4:-}" ]]; then
        cycles=35000
        if [[ "$variant" == edge ]]; then cycles=45000; fi
        jobs+=("$variant:$cycles=$bin")
        ln -s "../batch/$variant.log" "$dir/run.log"
    else
        xs_difftest "$variant" "$bin" "$dir/run.log" &
        pids+=("$!")
    fi
done
status=0
if [[ -n "${EMU_T4:-}" ]]; then
    python3 "$XS_SCRIPTS/sim_batch.py" --e-cps 360 "$out/batch" "${jobs[@]}" || status=1
else
    for pid in "${pids[@]}"; do wait "$pid" || status=1; done
fi
grep -q 'EDGE_PASS cases=19' "$out/edge/run.log" && grep -q 'HIT GOOD TRAP' "$out/edge/run.log" || status=1
python3 summarize_sweep.py "$out" "$mode" || status=1
exit "$status"

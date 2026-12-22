#!/usr/bin/env bash
# Compare scalar GEMV tile sizes without rerunning unrelated RTL backends.
set -euo pipefail

if [[ $# -lt 1 ]]; then
    echo "usage: $0 OUTPUT_ROOT [TILE ...]" >&2
    exit 2
fi

root="$1"
shift
here="$(cd "$(dirname "$0")" && pwd)"
if [[ $# -eq 0 ]]; then set -- 2 4 8; fi
tiles=("$@")
for tile in "$@"; do
    case "$tile" in
        2|4|8) ;;
        *) echo "unsupported scalar tile: $tile (choose 2, 4, or 8)" >&2; exit 2 ;;
    esac
done
for ((i = 0; i < ${#tiles[@]}; i++)); do
    for ((j = i + 1; j < ${#tiles[@]}; j++)); do
        if [[ "${tiles[$i]}" == "${tiles[$j]}" ]]; then
            echo "repeated scalar tile: ${tiles[$i]}" >&2
            exit 2
        fi
    done
done

mkdir -p "$root"
root="$(cd "$root" && pwd)"
baseline="$root/tile0"

run_scalar() {
    local tile="$1"
    local out="$root/tile$tile"
    if [[ -e "$out" ]]; then
        echo "refusing to reuse existing output: $out" >&2
        exit 2
    fi
    RUN_BACKENDS=scalar SCALAR_TILE="$tile" bash "$here/parallel.sh" "$out"
}

run_scalar_screen() {
    local tile="$1"
    local out="$root/tile$tile-screen"
    if [[ -e "$out" ]]; then
        echo "refusing to reuse existing output: $out" >&2
        exit 2
    fi
    RUN_BACKENDS=scalar NO_DIFF=1 SCALAR_TILE="$tile" bash "$here/parallel.sh" "$out"
}

if [[ -d "$baseline" ]]; then
    python3 "$here/check_model.py" --backends scalar "$baseline"
else
    run_scalar 0
fi

pids=()
for tile in "${tiles[@]}"; do
    run_scalar_screen "$tile" > "$root/tile$tile.runner.log" 2>&1 &
    pids+=("$!")
done

status=0
for i in "${!pids[@]}"; do
    if ! wait "${pids[$i]}"; then
        echo "scalar tile ${tiles[$i]} failed; see $root/tile${tiles[$i]}.runner.log" >&2
        status=1
    fi
done
if [[ "$status" -ne 0 ]]; then exit "$status"; fi

for tile in "${tiles[@]}"; do
    python3 "$here/check_scalar_pair.py" --tile "$tile" --candidate-no-diff \
        "$baseline" "$root/tile$tile-screen"
done

winner="$(python3 - "$root" "${tiles[@]}" <<'PY'
from pathlib import Path
import re
import sys
root = Path(sys.argv[1])
rows = []
for tile in sys.argv[2:]:
    text = (root / f"tile{tile}-screen" / "scalar.log").read_text(errors="replace")
    match = re.search(r"^MODEL_PASS 0 (\d+) (\d+)$", text, re.M)
    if not match:
        raise SystemExit(f"missing scalar measurement for tile {tile}")
    rows.append((int(match.group(1)), int(tile)))
cycles, tile = min(rows)
print(tile)
print(f"screen winner tile={tile} cycles={cycles} (DiffTest disabled)", file=sys.stderr)
PY
)"
echo "Running full DiffTest for selected tile $winner"
run_scalar "$winner"
python3 "$here/check_scalar_pair.py" --tile "$winner" \
    "$baseline" "$root/tile$winner"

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

# On the high-memory CPU runtime each model can use a separate core.
jobs=("${tiles[@]}")
if [[ -d "$baseline" ]]; then
    python3 "$here/check_model.py" "$baseline" --backends scalar
else
    jobs=(0 "${tiles[@]}")
fi
for tile in "${jobs[@]}"; do
    if [[ -e "$root/tile$tile" ]]; then
        echo "refusing to reuse existing output: $root/tile$tile" >&2
        exit 2
    fi
done

pids=()
for tile in "${jobs[@]}"; do
    RUN_BACKENDS=scalar SCALAR_TILE="$tile" NO_DIFF=0 STANDALONE_ONLY=0 \
        bash "$here/parallel.sh" "$root/tile$tile" > "$root/tile$tile.runner.log" 2>&1 &
    pids+=("$!")
done
status=0
for i in "${!pids[@]}"; do
    if ! wait "${pids[$i]}"; then
        echo "scalar tile ${jobs[$i]} failed; see $root/tile${jobs[$i]}.runner.log" >&2
        status=1
    fi
done
if [[ "$status" -ne 0 ]]; then exit "$status"; fi

cd "$here"
python3 - "$root" "${tiles[@]}" <<'RANK'
from pathlib import Path
import sys
from check_scalar_pair import check_pair

root = Path(sys.argv[1])
rows = []
for tile in sys.argv[2:]:
    bh, ch, base, cand = check_pair(root / "tile0", root / f"tile{tile}", tile)
    print(f"SCALAR_PAIR_PASS tile={tile} cycles={cand[0]} instret={cand[1]} "
          f"delta={cand[0]-base[0]} baseline_sha256={bh} candidate_sha256={ch}")
    rows.append((cand[0], int(tile)))
cycles, tile = min(rows + [(base[0], 0)])
print(f"DiffTest winner tile={tile} cycles={cycles}")
RANK

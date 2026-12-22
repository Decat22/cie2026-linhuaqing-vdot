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
for tile in "$@"; do
    case "$tile" in
        2|4|8) ;;
        *) echo "unsupported scalar tile: $tile (choose 2, 4, or 8)" >&2; exit 2 ;;
    esac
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

if [[ -d "$baseline" ]]; then
    python3 "$here/check_model.py" --backends scalar "$baseline"
else
    run_scalar 0
fi

for tile in "$@"; do
    run_scalar "$tile"
    python3 "$here/check_scalar_pair.py" --tile "$tile" \
        "$baseline" "$root/tile$tile"
done

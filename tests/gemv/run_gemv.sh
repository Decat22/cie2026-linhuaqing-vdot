#!/usr/bin/env bash
# Build the six backends into one image and report only verified samples.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
source "$HERE/../../scripts/xs_runtime.sh"
xs_find_runtime
prefix="$HERE/STEP9_GEMV"
work=$(mktemp -d "${TMPDIR:-/tmp}/dcie-gemv.XXXXXXXX")
xs_run_suite gemv "$HERE" "$prefix" "$work"
python3 "$XS_SCRIPTS/summarize_gemv.py" "$work/gemv_run.log" | tee "${prefix}_SUMMARY.txt"

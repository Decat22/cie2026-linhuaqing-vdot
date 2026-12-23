#!/usr/bin/env bash
# SIM_SSH_HOST accepts an SSH config alias or user@host. Paths are remote.
set -euo pipefail
case "${1:-}" in
    --wait|--wait-all) cmd=(python3 scripts/sim_batch.py "$1") ;;
    --once|'') cmd=(python3 scripts/sim_monitor.py --log-dir) ;;
    *) echo 'Usage: SIM_SSH_HOST=user@host bash scripts/sim_tui.sh [--once|--wait|--wait-all]' >&2; exit 2 ;;
esac
: "${SIM_SSH_HOST:=${SSH_HOST:-}}"
: "${SIM_SSH_HOST:?Set SIM_SSH_HOST to the SSH destination}"
key=${SIM_SSH_KEY:-${SSH_KEY:-}}
opts=(-o ControlPath=none -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -o ConnectTimeout=20)
if [[ -n "$key" ]]; then
    opts+=(-o IdentitiesOnly=yes -i "$key")
fi
if [[ -n "${SIM_SSH_PORT:-}" ]]; then opts+=(-p "$SIM_SSH_PORT"); fi
if [[ -t 1 && -t 0 && $# -eq 0 ]]; then opts+=(-t); fi
# Expand only an explicit leading ~/ on the remote host. Preserve spaces
# and shell metacharacters in both directory names.
remote_path() {
    case "$1" in
        '~') printf '"$HOME"' ;;
        '~/'*) printf '"$HOME"/%q' "${1:2}" ;;
        *) printf '%q' "$1" ;;
    esac
}
printf -v args '%q ' "${cmd[@]}"
args+=$(remote_path "${SIM_LOG_DIR:-tests/results/sim-current}")
case "${1:-}" in
    --once) args+=" --once" ;;
    '') args+=" --follow" ;;
esac
remote=$(remote_path "${SIM_REMOTE_DIR:-${REMOTE_DIR:-DCIE2026}}")
exec ssh "${opts[@]}" -- "$SIM_SSH_HOST" "cd -- $remote && $args"

#!/usr/bin/env bash
# Attach to the current Fedora batch with a single SSH connection.
set -euo pipefail
SSH_OPTS=(-o ControlPath=none -o IdentityAgent=none -o IdentitiesOnly=yes
          -i "$HOME/.ssh/id_ed25519_rk3588" -o ServerAliveInterval=10
          -o ServerAliveCountMax=3 -o ConnectTimeout=20)
case "${1:-}" in
    --wait) command='python3 scripts/sim_batch.py --wait tests/results/sim-current' ;;
    --wait-all) command='python3 scripts/sim_batch.py --wait-all tests/results/sim-current' ;;
    --once) command='python3 scripts/sim_monitor.py --log-dir tests/results/sim-current --once' ;;
    '') command='python3 scripts/sim_monitor.py --log-dir tests/results/sim-current --follow' ;;
    *) echo 'Usage: bash scripts/sim_tui.sh [--once|--wait|--wait-all]' >&2; exit 2 ;;
esac
if [[ -t 1 && -t 0 && $# -eq 0 ]]; then
    SSH_OPTS+=(-t)
fi
exec ssh "${SSH_OPTS[@]}" fedora "cd ~/DCIE2026 && $command"

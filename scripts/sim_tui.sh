#!/usr/bin/env bash
# Attach to the current Fedora batch with a single SSH connection.
set -euo pipefail
SSH_OPTS=(-o ControlPath=none -o IdentityAgent=none -o IdentitiesOnly=yes
          -i "$HOME/.ssh/id_ed25519_rk3588" -o ServerAliveInterval=10
          -o ServerAliveCountMax=3 -o ConnectTimeout=20)
if [[ -t 1 && -t 0 ]]; then
    SSH_OPTS+=(-t)
fi
exec ssh "${SSH_OPTS[@]}" fedora 'cd ~/DCIE2026 && python3 scripts/sim_monitor.py --log-dir tests/results/sim-current --follow'

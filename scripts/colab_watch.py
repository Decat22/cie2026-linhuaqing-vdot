"""Probe an existing Colab SSH session. Never create, restart or stop a VM."""
import argparse
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time


def probe_command(session, identity, root):
    # Command mode resolves an existing session. A bare shell can auto-create.
    remote = """cd -- %s || exit 3
printf 'boot='
cat /proc/sys/kernel/random/boot_id || exit 4
date -u
ps -C emu -C verilator_bin -C make -C cc1plus -C java -o pid,stat,time,etime,comm || :
find . -maxdepth 3 -type f -name '*.log' -printf '%%T@ %%s %%p\\n' | sort -nr | head -8
find . -maxdepth 3 -type f -name '*.exit' -exec grep -HE '^[0-9]+$' {} +
""" % shlex.quote(root)
    return ["colab", "ssh", "-s", session, "--identity", str(identity), "--", remote]


def run(argv, timeout):
    proc = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.PIPE, text=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
        return proc.returncode, out
    except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        if isinstance(exc, KeyboardInterrupt):
            raise
        return 124, ""


def watch(args):
    boot = None
    while True:
        rc, out = run(probe_command(args.session, args.identity, args.root), args.timeout)
        print(out, end="", flush=True)
        current = next((line for line in out.splitlines() if line.startswith("boot=")), None)
        if rc or not current or (boot and current != boot):
            print(f"SSH probe failed or runtime changed (rc={rc}). Checking allocation.",
                  file=sys.stderr, flush=True)
            for cmd in ("sessions", "usage"):
                status, info = run(["colab", cmd], args.timeout)
                print(f"{cmd} rc={status}\n{info}", flush=True)
            return 1
        if args.once:
            return 0
        boot = current
        time.sleep(args.interval)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("session")
    p.add_argument("--identity", type=Path, default=Path.home()/".ssh/colab-yolo.pub")
    p.add_argument("--root", default="/content")
    p.add_argument("--timeout", type=int, default=20)
    p.add_argument("--interval", type=int, default=30)
    p.add_argument("--once", action="store_true")
    opts = p.parse_args()
    if min(opts.interval, opts.timeout) < 1:
        p.error("interval and timeout must be positive")
    sys.exit(watch(opts))

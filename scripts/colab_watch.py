"""Probe an existing Colab SSH session. Never create, restart or stop a VM."""
import argparse
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time
import select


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


def terminate(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:
        proc.kill()


def run(argv, timeout):
    proc = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.PIPE, text=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
        return proc.returncode, out
    except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        terminate(proc)
        proc.communicate()
        if isinstance(exc, KeyboardInterrupt):
            raise
        return 124, ""


def stream(argv, interval, timeout):
    """Keep one SSH channel open. Require a complete heartbeat each period."""
    proc = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.PIPE)
    deadline = time.monotonic() + timeout
    boot = None
    pending = b""
    current = None
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([proc.stdout], [], [], left)[0]:
                return 124
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                return 255
            pending += chunk
            while b"\n" in pending:
                raw, pending = pending.split(b"\n", 1)
                line = raw.decode(errors="replace").rstrip("\r")
                print(line, flush=True)
                if line.startswith("boot="):
                    current = line[5:]
                if line == "DCIE_HEARTBEAT":
                    if not current or (boot and current != boot):
                        return 1
                    boot, current = current, None
                    deadline = time.monotonic() + interval + timeout
    finally:
        if proc.poll() is None:
            terminate(proc)
        proc.wait()
        proc.stdout.close()


def watch(args):
    cmd = probe_command(args.session, args.identity, args.root)
    if args.once:
        rc, out = run(cmd, args.timeout)
        print(out, end="", flush=True)
        if not rc and any(line.startswith("boot=") and line[5:] for line in out.splitlines()):
            return 0
    else:
        cd, body = cmd[-1].split("\n", 1)
        cmd[-1] = (cd + "\nwhile :; do\n" + body +
                   f"echo DCIE_HEARTBEAT\nsleep {args.interval} || exit 5\ndone")
        rc = stream(cmd, args.interval, args.timeout)
    print(f"SSH probe failed or runtime changed (rc={rc}). Checking allocation.",
          file=sys.stderr, flush=True)
    for name in ("sessions", "usage"):
        status, info = run(["colab", name], args.timeout)
        print(f"{name} rc={status}\n{info}", flush=True)
    return 1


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

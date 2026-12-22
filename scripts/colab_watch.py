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


def job_probe(pid, exit_file):
    """Watch an emu process with a fresh exit file written by its parent."""
    if pid < 1:
        raise ValueError("invalid emu PID")
    return f"""
result={shlex.quote(str(exit_file))}
sample=$(awk '$2 == "(emu)" && $3 !~ /^[ZXTt]$/ {{print $22, $14+$15}}' /proc/{pid}/stat 2>/dev/null)
if [ -z "$sample" ] && [ ! -s "$result" ]; then sleep 1; fi
if [ -s "$result" ]; then
    status=$(cat -- "$result") || exit 6
    case "$status" in
        ''|*[!0-9]*) exit 6 ;;
        *) echo "DCIE_EXIT=$status" ;;
    esac
else
    echo "DCIE_CPU=$sample"
fi
"""


class JobMonitor:
    def __init__(self, pids, stall_samples):
        self.pids = set(pids)
        self.last = {}
        self.stale = {}
        self.done = set()
        self.frame = {}
        self.pid = None
        self.stall_samples = stall_samples

    def receive(self, line):
        if line.startswith("DCIE_PID="):
            self.pid = line.split("=", 1)[1]
        elif line.startswith(("DCIE_CPU=", "DCIE_EXIT=")):
            if self.pid in self.frame:
                return 3
            self.frame[self.pid] = line.split("=", 1)
        elif line == "DCIE_HEARTBEAT":
            if self.pids and self.frame.keys() != self.pids:
                print("Incomplete job heartbeat", file=sys.stderr)
                return 3
            for pid, (kind, value) in self.frame.items():
                if kind == "DCIE_EXIT":
                    if value != "0":
                        return 2
                    self.done.add(pid)
                    continue
                sample = value.split()
                if pid in self.done or len(sample) != 2 or not all(v.isdecimal() for v in sample):
                    print(f"emu {pid} missing or stopped without exit status", file=sys.stderr)
                    return 3
                last = self.last.get(pid)
                if last and last[0] != sample[0]:
                    print(f"emu {pid} PID reused", file=sys.stderr)
                    return 3
                self.stale[pid] = self.stale.get(pid, 0) + 1 if last == sample else 0
                if self.stale[pid] >= self.stall_samples:
                    print(f"emu {pid} CPU time stopped advancing", file=sys.stderr)
                    return 3
                self.last[pid] = sample
            self.frame.clear()
            self.pid = None
            if self.done and (not self.pids or self.done == self.pids):
                return 0


def stream(argv, interval, timeout, stall_samples=3, pids=()):
    """Keep one SSH channel open. Require a complete heartbeat each period."""
    proc = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.PIPE)
    deadline = time.monotonic() + timeout
    boot = None
    pending = b""
    jobs = JobMonitor(pids, stall_samples)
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
                if line == "DCIE_HEARTBEAT" and (not current or (boot and current != boot)):
                    return 1
                status = jobs.receive(line)
                if status is not None:
                    return status
                if line == "DCIE_HEARTBEAT":
                    boot, current = current, None
                    deadline = time.monotonic() + interval + timeout
    finally:
        if proc.poll() is None:
            terminate(proc)
        proc.wait()
        proc.stdout.close()


def watch(args):
    cmd = probe_command(args.session, args.identity, args.root)
    jobs = list(getattr(args, "job", ()))
    if getattr(args, "pid", None):
        jobs.append((str(args.pid), args.exit_file))
    for pid, path in jobs:
        cmd[-1] += f"echo DCIE_PID={int(pid)}\n" + job_probe(int(pid), path)
    if args.once:
        rc, out = run(cmd, args.timeout)
        print(out, end="", flush=True)
        if not rc and any(line.startswith("boot=") and line[5:] for line in out.splitlines()):
            return 0
    else:
        cd, body = cmd[-1].split("\n", 1)
        cmd[-1] = (cd + "\nwhile :; do\n" + body +
                   f"echo DCIE_HEARTBEAT\nsleep {args.interval} || exit 5\ndone")
        rc = stream(cmd, args.interval, args.timeout, pids=[str(int(pid)) for pid, _ in jobs])
        if rc in (0, 2, 3):
            return rc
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
    p.add_argument("--pid", type=int, help="running emu PID on the VM")
    p.add_argument("--exit-file", help="fresh status file relative to --root, written after emu exits")
    p.add_argument("--job", nargs=2, action="append", default=[], metavar=("PID", "EXIT_FILE"),
                   help="repeat to monitor several jobs on a single SSH connection")
    opts = p.parse_args()
    if opts.job:
        if opts.once or opts.pid is not None or opts.exit_file is not None:
            p.error("use --job separately from --once and --pid/--exit-file")
        if any(not pid.isdecimal() or int(pid) < 1 or not path for pid, path in opts.job):
            p.error("each job needs a positive PID and a status path")
        if (len({int(pid) for pid, _ in opts.job}) != len(opts.job)
                or len({path for _, path in opts.job}) != len(opts.job)):
            p.error("each job needs a distinct PID and status path")
    if (opts.pid is None) != (opts.exit_file is None):
        p.error("--pid and --exit-file must be specified together")
    if opts.pid is not None and (opts.pid < 1 or opts.once or not opts.exit_file):
        p.error("job monitoring needs a positive PID, a status path and continuous mode")
    if min(opts.interval, opts.timeout) < 1:
        p.error("interval and timeout must be positive")
    sys.exit(watch(opts))

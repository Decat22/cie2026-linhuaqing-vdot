"""Launch a detached command with a unique output directory and atomic status."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import shlex
import subprocess
import sys
import time


def publish(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(f"{value}\n")
    tmp.replace(path)


def supervise(out, command):
    publish(out / "start.utc", datetime.now(timezone.utc).isoformat())
    with (out / "run.log").open("xb") as log:
        try:
            child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        except OSError as exc:
            log.write(str(exc).encode())
            status = 127
        else:
            publish(out / "run.pid", child.pid)
            rc = child.wait()
            status = rc if rc >= 0 else 128 - rc
    publish(out / "end.utc", datetime.now(timezone.utc).isoformat())
    publish(out / "run.exit", status)


def launch(out, command):
    out = out.resolve()
    out.mkdir()
    publish(out / "command.txt", shlex.join(command))
    with (out / "launcher.log").open("xb") as log:
        supervisor = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--supervise", str(out), *command],
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(100):
        if (out / "run.pid").exists():
            print("pid=" + (out / "run.pid").read_text().strip(), "output=" + str(out))
            return
        if supervisor.poll() is not None:
            break
        time.sleep(.05)
    raise SystemExit(f"No PID published. Inspect {out}/launcher.log and run.log before retrying.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--supervise", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("output", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error("expected a command")
    (supervise if args.supervise else launch)(args.output, args.command)

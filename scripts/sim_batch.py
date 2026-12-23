#!/usr/bin/env python3
"""Run a Fedora emu_t4 batch. Each job is NAME[:ESTIMATED_CYCLES]=IMAGE."""
import argparse
from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time

from check_finals import MARKERS, check
from start_job import publish

ROOT = Path(__file__).resolve().parents[1]
SLOTS = ("0-3", "4-7", "8-11")


@dataclass(frozen=True)
class Job:
    name: str
    cycles: int
    image: Path


@dataclass
class Active:
    job: Job
    proc: subprocess.Popen
    slot: str
    started: float


def parse_job(spec):
    key, _, image = spec.partition("=")
    name, sep, estimate = key.partition(":")
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name) or name == "batch"
            or not image or (sep and (not estimate.isdecimal() or int(estimate) <= 0))):
        raise argparse.ArgumentTypeError("expected NAME[:ESTIMATED_CYCLES]=IMAGE")
    return Job(name, int(estimate or 0), Path(image).resolve())


def next_for_pcore(active, queued, now, e_cps):
    """Compare estimates only at completion events. Queue order breaks ties."""
    def remaining(run):
        return max(0, run.job.cycles - (now - run.started) * e_cps)

    if any(run.slot == SLOTS[0] for run in active):
        return None
    best = max(active, key=remaining, default=None)
    if queued and (best is None or queued[0].cycles > remaining(best)):
        return queued[0]
    return best


def validate(job, text, rc):
    if rc or text.count("Difftest enabled") != 1 or text.count("HIT GOOD TRAP") != 1 or re.search(
            r"HIT BAD TRAP|ABORT|different at pc|_FAIL\b|EXCEEDING CYCLE/INSTR LIMIT", text):
        raise ValueError(f"exit={rc} or incomplete DiffTest")
    suite = job.name if job.name in MARKERS else job.image.stem
    if suite == "gemv" or "6-Tier GEMV" in text or "GEMV_ALL_PASS" in text:
        samples = check("gemv", text)
        if "VDOT16ACC" in samples:
            values = samples["VDOT16ACC"]["CYCLES"]
            return f"vdot16acc={sum(values)/len(values):.2f}"
    elif suite in MARKERS:
        check(suite, text)
    model_names = ("scalar", "rvv", "vdot", "vdotacc")
    if "MODEL_BEGIN" in text or job.name in model_names or job.image.stem in model_names:
        sys.path.insert(0, str(ROOT / "tests/tiny_llm"))
        try:
            from check_model import BACKENDS, validate as check_model
            from oracle import generate, weights
        finally:
            sys.path.pop(0)
        backend = job.name if job.name in BACKENDS else job.image.stem
        if backend not in BACKENDS:
            raise ValueError("expected model job name or image stem to identify the backend")
        tokens = " ".join(str(token) for token, _ in generate(weights()))
        cycles, instret = check_model(text, str(rc), BACKENDS.index(backend), tokens)
        return f"model={cycles} instret={instret}"
    match = re.search(r"cycleCnt\s*=\s*(\d+(?:,\d{3})*)", text)
    return f"cycles={match[1]}" if match else ""


def migrate(run):
    # Only called on an unreaped child. A finished child's PID cannot be reused.
    result = subprocess.run(["taskset", "-acp", SLOTS[0], str(run.proc.pid)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        if run.proc.poll() is not None:
            return False
        raise RuntimeError(result.stderr.strip())
    run.slot = SLOTS[0]
    return True


def schedule(out, jobs, emu, ref, e_cps):
    queued = sorted(jobs, key=lambda job: -job.cycles)
    active = []
    failed = False

    def event(msg):
        print(msg, flush=True)
        with (out / "batch.events").open("a") as stream:
            print(time.strftime("%H:%M:%S"), msg, file=stream)

    def launch(slot):
        job = queued.pop(0)
        with (out / (job.name + ".log")).open("xb") as stream:
            proc = subprocess.Popen(["taskset", "-c", slot, str(emu), "-i", str(job.image),
                                     "--diff", str(ref), "--ram-size=256MB", "--no-snapshot"],
                                    stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
        run = Active(job, proc, slot, time.monotonic())
        active.append(run)
        selector.register(os.pidfd_open(proc.pid), selectors.EVENT_READ, run)
        publish(out / (job.name + ".pid"), proc.pid)
        event(f"START {job.name} pid={proc.pid} cpu={slot}")

    def assign():
        best = next_for_pcore(active, queued, time.monotonic(), e_cps)
        if isinstance(best, Job):
            launch(SLOTS[0])
        elif best:
            old = best.slot
            if migrate(best):
                event(f"MOVE {best.job.name} pid={best.proc.pid} cpu={old}->{best.slot}")
        for slot in SLOTS[1:]:
            if queued and all(run.slot != slot for run in active):
                launch(slot)

    with selectors.DefaultSelector() as selector:
        try:
            assign()
            while active:
                finished = []
                for key, _ in selector.select():
                    run = key.data
                    selector.unregister(key.fd)
                    os.close(key.fd)
                    run.proc.wait()
                    active.remove(run)
                    finished.append(run)
                # Refill slots before parsing potentially large PERF dumps.
                assign()
                for run in finished:
                    name = run.job.name
                    rc = run.proc.returncode
                    try:
                        detail = validate(run.job, (out / (name + ".log")).read_text(errors="replace"), rc)
                        verdict = "PASS"
                    except ValueError as exc:
                        verdict, detail, failed = "FAIL", str(exc), True
                    publish(out / (name + ".verdict"), verdict)
                    publish(out / (name + ".exit"), rc if rc >= 0 else 128 - rc)
                    event(f"{verdict} {name} {detail}".rstrip())
        finally:
            for key in list(selector.get_map().values()):
                os.close(key.fd)
            for run in active:
                if run.proc.poll() is None:
                    run.proc.terminate()
                run.proc.wait()
                publish(out / (run.job.name + ".verdict"), "FAIL")
                publish(out / (run.job.name + ".exit"), 130)
    return int(failed)


def wait(out):
    # The supervisor holds an exclusive lock until all verdicts are published.
    with (out / "batch.jobs").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
    print((out / "batch.events").read_text(), end="")
    if not (out / "batch.exit").is_file():
        raise SystemExit("supervisor exited without publishing batch.exit")
    return int((out / "batch.exit").read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh batch directory, or previous output with --wait")
    parser.add_argument("jobs", nargs="*", type=parse_job)
    parser.add_argument("--wait", action="store_true", help="block until an existing batch finishes")
    parser.add_argument("--e-cps", type=int, default=0, help="estimated guest cycles/s on E cores")
    args = parser.parse_args()
    out = args.output.resolve()
    if args.wait:
        if args.jobs:
            parser.error("--wait takes only an output directory")
        return wait(out)
    names = [job.name for job in args.jobs]
    if not names or len(names) != len(set(names)) or args.e_cps < 0:
        parser.error("provide unique jobs and non-negative --e-cps")
    if not hasattr(os, "pidfd_open") or not set(range(12)) <= os.sched_getaffinity(0):
        parser.error("requires Linux pidfds and Fedora CPU groups 0-3,4-7,8-11")
    emu = Path(os.environ.get("EMU_T4", Path.home() / "xs-env/XiangShan/build/emu_t4"))
    ref = Path(os.environ.get("NEMU_SO", Path.home() / "xs-env/NEMU/build/riscv64-nemu-interpreter-so"))
    if not emu.is_file() or not os.access(emu, os.X_OK) or not ref.is_file():
        parser.error("check EMU_T4 and NEMU_SO")
    for job in args.jobs:
        if not job.image.is_file():
            parser.error(f"missing image: {job.image}")
    out.mkdir()
    with (out / "batch.jobs.tmp").open("x") as lock, emu.open("rb") as slots:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.write("\n".join(names) + "\n")
        lock.flush()
        (out / "batch.jobs.tmp").rename(out / "batch.jobs")
        (out / "batch.events").touch()
        publish(out / "batch.pid", os.getpid())
        rc = 1
        try:
            fcntl.flock(slots, fcntl.LOCK_EX)
            if subprocess.run(["pgrep", "-x", "emu|emu_t4"], stdout=subprocess.DEVNULL).returncode != 1:
                parser.error("another simulator is running outside this batch")
            current = ROOT / "tests/results/sim-current"
            if current.exists() and not current.is_symlink():
                parser.error(f"expected a symlink at {current}")
            tmp = current.with_name(f".sim-{os.getpid()}")
            tmp.symlink_to(out, target_is_directory=True)
            publish(out / "batch.started", time.time())
            tmp.replace(current)
            rc = schedule(out, args.jobs, emu, ref, args.e_cps)
        finally:
            publish(out / "batch.exit", rc)
        return rc


if __name__ == "__main__":
    sys.exit(main())

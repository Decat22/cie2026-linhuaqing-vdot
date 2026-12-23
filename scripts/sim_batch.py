#!/usr/bin/env python3
"""Run a Fedora emu_t4 batch. Each job is NAME[:ESTIMATED_CYCLES]=IMAGE."""
import argparse
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import re
import selectors
import socket
import subprocess
import sys
import time

from check_finals import DOUBLE_TRAP, MARKERS, check
from start_job import publish
from sim_pool import receive, submit

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "tests/results"
QUEUE = RESULTS / ".sim-pool"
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
    batch: object = None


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
        rate = run.batch.e_cps if run.batch else e_cps
        return max(0, run.job.cycles - (now - run.started) * rate)

    if any(run.slot == SLOTS[0] for run in active):
        return None
    best = max(active, key=remaining, default=None)
    if queued and (best is None or queued[0].cycles > remaining(best)):
        return queued[0]
    return best


def validate(job, text, rc):
    if DOUBLE_TRAP.search(text):
        raise ValueError("trap at pc=0xe before AM exit")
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


@dataclass(eq=False)
class Batch:
    out: Path
    jobs: list
    ref: Path
    e_cps: int
    client: object = None
    lock: object = None
    done: int = 0
    failed: bool = False

    def event(self, msg):
        print(msg, flush=True)
        with (self.out / "batch.events").open("a") as stream:
            print(time.strftime("%H:%M:%S"), msg, file=stream)

    def finish(self):
        publish(self.out / "batch.exit", int(self.failed))
        if self.lock:
            self.lock.close()
        if self.client:
            with self.client:
                try:
                    self.client.sendall(b"1")
                except OSError:
                    pass  # A disconnected submitter can reattach with --wait.

    def abort(self, reason):
        """Publish a terminal state even for jobs that never got a CPU slot."""
        self.failed = True
        for job in self.jobs:
            status = self.out / (job.name + ".exit")
            if not status.exists():
                publish(self.out / (job.name + ".verdict"), "FAIL")
                publish(status, 125)
        self.event(f"FAIL {reason}")
        self.finish()


def admission(client, lock, emu):
    out = Path(os.readlink(f"/proc/self/fd/{lock.fileno()}")).parent
    plan = json.loads((out / "batch.json").read_text())
    jobs = [parse_job(spec) for spec in plan["jobs"]]
    batch = Batch(out, jobs, Path(plan["ref"]), plan["e_cps"], client, lock)
    if Path(plan["emu"]) != emu:
        batch.abort("conflicting EMU_T4 in active pool")
        return None
    publish(out / "batch.pid", os.getpid())
    return batch


def show_batches(batches):
    """sim-current names the oldest unfinished batch, or the last finished one."""
    if batches:
        current = RESULTS / "sim-current"
        if current.exists() and not current.is_symlink():
            raise RuntimeError(f"expected a symlink at {current}")
        tmp = current.with_name(f".sim-{os.getpid()}")
        tmp.symlink_to(batches[0].out, target_is_directory=True)
        tmp.replace(current)
    publish(QUEUE / "active.json", json.dumps([str(b.out) for b in batches]))


def run_batches(emu, batches, listener=None):
    queued = []
    active = []
    failed = False

    def enqueue(batch):
        queued.extend((job, batch) for job in batch.jobs)
        queued.sort(key=lambda pair: -pair[0].cycles)

    def admit():
        while listener:
            arrivals = list(receive(listener, QUEUE, idle=not batches))
            if not arrivals:
                break
            for client, lock in arrivals:
                batch = admission(client, lock, emu)
                if batch:
                    batches.append(batch)
                    enqueue(batch)
            show_batches(batches)
            if batches:
                break

    def launch(slot):
        job, batch = queued.pop(0)
        out = batch.out
        if not (out / "batch.started").exists():
            publish(out / "batch.started", time.time())
        with (out / (job.name + ".log")).open("xb") as stream:
            proc = subprocess.Popen(["taskset", "-c", slot, str(emu), "-i", str(job.image),
                                     "--diff", str(batch.ref), "--ram-size=256MB", "--no-snapshot"],
                                    stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
        run = Active(job, proc, slot, time.monotonic(), batch)
        active.append(run)
        selector.register(os.pidfd_open(proc.pid), selectors.EVENT_READ, run)
        publish(out / (job.name + ".pid"), proc.pid)
        batch.event(f"START {job.name} pid={proc.pid} cpu={slot}")

    def assign():
        waiting = [queued[0][0]] if queued else []
        best = next_for_pcore(active, waiting, time.monotonic(), 0)
        if isinstance(best, Job):
            launch(SLOTS[0])
        elif best:
            old = best.slot
            if migrate(best):
                best.batch.event(f"MOVE {best.job.name} pid={best.proc.pid} cpu={old}->{best.slot}")
        for slot in SLOTS[1:]:
            if queued and all(run.slot != slot for run in active):
                launch(slot)

    for batch in batches:
        enqueue(batch)
    with selectors.DefaultSelector() as selector:
        if listener:
            listener.setblocking(False)
            selector.register(listener, selectors.EVENT_READ)
        try:
            admit()
            assign()
            while active:
                finished = []
                incoming = False
                for key, _ in selector.select():
                    run = key.data
                    if run is None:
                        incoming = True
                        continue
                    selector.unregister(key.fd)
                    os.close(key.fd)
                    run.proc.wait()
                    active.remove(run)
                    finished.append(run)
                # Refill slots before parsing potentially large PERF dumps.
                if incoming:
                    admit()
                assign()
                for run in finished:
                    batch = run.batch
                    name = run.job.name
                    rc = run.proc.returncode
                    try:
                        log = batch.out / (name + ".log")
                        detail = validate(run.job, log.read_text(errors="replace"), rc)
                        verdict = "PASS"
                    except ValueError as exc:
                        verdict, detail, batch.failed, failed = "FAIL", str(exc), True, True
                    publish(batch.out / (name + ".verdict"), verdict)
                    publish(batch.out / (name + ".exit"), rc if rc >= 0 else 128 - rc)
                    batch.event(f"{verdict} {name} {detail}".rstrip())
                    batch.done += 1
                    if batch.done == len(batch.jobs):
                        batches.remove(batch)
                        batch.finish()
                        if listener:
                            show_batches(batches)
                if not active:
                    admit()
                    assign()
        finally:
            for key in list(selector.get_map().values()):
                if key.data is not None:
                    os.close(key.fd)
            for run in active:
                if run.proc.poll() is None:
                    run.proc.terminate()
                run.proc.wait()
                publish(run.batch.out / (run.job.name + ".verdict"), "FAIL")
                publish(run.batch.out / (run.job.name + ".exit"), 130)
            for batch in batches:
                batch.abort("simulation pool interrupted")
            if listener and batches:
                show_batches([])
    return int(failed)


def serve(listener, emu):
    # Keep compatibility with older supervisors and fail closed on unowned emu.
    with listener, emu.open("rb") as slots:
        fcntl.flock(slots, fcntl.LOCK_EX)
        if subprocess.run(["pgrep", "-x", "emu|emu_t4"], stdout=subprocess.DEVNULL).returncode != 1:
            raise RuntimeError("another simulator is running outside the pool")
        return run_batches(emu, [], listener)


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
    waiting = parser.add_mutually_exclusive_group()
    waiting.add_argument("--wait", action="store_true", help="block until an existing batch finishes")
    waiting.add_argument("--wait-all", action="store_true", help="wait for all batches visible at entry")
    parser.add_argument("--e-cps", type=int, default=360, help="estimated guest cycles/s on E cores")
    args = parser.parse_args()
    out = args.output.resolve()
    if args.wait or args.wait_all:
        if args.jobs:
            parser.error("--wait takes only an output directory")
        if args.wait_all:
            from sim_monitor import live_directories
            status = 0
            for directory in live_directories(args.output):
                print(directory)
                status |= wait(directory)
            return status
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
    plan = dict(emu=str(emu.resolve()), ref=str(ref.resolve()), e_cps=args.e_cps,
                jobs=[f"{job.name}{':' + str(job.cycles) if job.cycles else ''}={job.image}"
                      for job in args.jobs])
    publish(out / "batch.json", json.dumps(plan))
    (out / "batch.events").touch()
    with (out / "batch.jobs.tmp").open("x+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.write("\n".join(names) + "\n")
        lock.flush()
        (out / "batch.jobs.tmp").rename(out / "batch.jobs")
        try:
            if not submit(QUEUE, lock, emu.resolve(), out / "batch.pool.log"):
                raise ConnectionError("supervisor disconnected")
        except OSError as exc:
            # An error after descriptor transfer can occur while the worker
            # still owns this batch. Let it finish before recording a failure.
            lock.close()
            with (out / "batch.jobs").open() as manifest:
                fcntl.flock(manifest, fcntl.LOCK_EX)
                if not (out / "batch.exit").exists():
                    Batch(out, args.jobs, ref, args.e_cps).abort(f"pool submission: {exc}")
    return wait(out)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--serve":
        sys.exit(serve(socket.socket(fileno=int(sys.argv[2])), Path(sys.argv[3])))
    sys.exit(main())

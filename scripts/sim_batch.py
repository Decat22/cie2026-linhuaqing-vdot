#!/usr/bin/env python3
"""Run a Fedora DiffTest batch. Each job is NAME[:ESTIMATED_CYCLES]=IMAGE."""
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
from sim_pool import ExternalSimulators, receive, submit

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "tests/results"
QUEUE = RESULTS / ".sim-pool"
SLOTS = ("0-3", "4-7", "8-11")
P_CPUS = tuple(map(str, range(4)))
E_CPUS = {"4-7": tuple(map(str, range(4, 8))), "8-11": tuple(map(str, range(8, 12)))}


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
    # Single-thread jobs retain a home on E cores during a temporary promotion.
    home: str = ""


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
    best = max((r for r in active if not r.home), key=remaining, default=None)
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


def migrate(run, target=SLOTS[0]):
    # Only called on an unreaped child. A finished child's PID cannot be reused.
    result = subprocess.run(["taskset", "-acp", target, str(run.proc.pid)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        if run.proc.poll() is not None:
            return False
        raise RuntimeError(result.stderr.strip())
    run.slot = target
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
    single: Path = None
    single_max: int = 0

    def short(self, job):
        return self.single is not None and 0 < job.cycles <= self.single_max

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
    if plan.get("single"):
        batch.single = Path(plan["single"])
        batch.single_max = plan["single_max"]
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


def e_placements(queued, active, reserved=()):
    """Allocate whole groups first, then split complete waves of four short jobs."""
    pending = list(queued)
    short = [pair for pair in pending if pair[1].short(pair[0])]
    occupied = {r.home or r.slot for r in active}
    occupied.update(reserved)
    groups, partial = [], []
    for group, cores in E_CPUS.items():
        if group in occupied:
            continue
        free = [cpu for cpu in cores if cpu not in occupied]
        if len(free) == len(cores):
            groups.append(group)
        else:
            partial.extend(free)

    # Splitting a group consumes three extra jobs. Never leave an entire
    # group idle or give both E groups to singles while long jobs wait.
    split = min(len(groups), len(short) // 4, max(0, len(pending) - len(groups)) // 3)
    if len(short) < len(pending) and not occupied.intersection(E_CPUS):
        split = min(split, max(0, len(groups) - 1))
    for group in groups[:len(groups) - split]:
        if not pending:
            break
        # Keep the required single-capable jobs for the reserved wave,
        # including when batches with different thresholds share the pool.
        if split and len(short) == split * 4:
            pair = next(pair for pair in pending if pair not in short)
        else:
            pair = pending[0]
        pending.remove(pair)
        if pair in short:
            short.remove(pair)
        yield group, pair
    for group in groups[len(groups) - split:]:
        for cpu in E_CPUS[group]:
            pair = short.pop(0)
            pending.remove(pair)
            yield cpu, pair
    # Leave a partial group to drain when a T4 is still waiting.
    if len(short) == len(pending):
        yield from zip(partial, short)


def move(run, target):
    old = run.slot
    if migrate(run, target):
        run.batch.event(f"MOVE {run.job.name} pid={run.proc.pid} cpu={old}->{target}")


def balance_singles(active, restore, reserved=()):
    """Use spare P cores for a single-thread tail, yielding to an incoming T4."""
    if restore:
        for run in active:
            if run.home and run.slot != run.home:
                move(run, run.home)
        return
    occupied = {r.slot for r in active}
    free = [cpu for cpu in P_CPUS if cpu not in occupied and cpu not in reserved]
    candidates = [r for r in active if r.home and r.slot == r.home]
    candidates.sort(key=lambda r: -r.job.cycles)
    for target, run in zip(free, candidates):
        move(run, target)


def run_batches(emu, batches, listener=None):
    queued = []
    active = []
    failed = False
    external = ExternalSimulators()
    last_reserved = set()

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

    def launch(slot, pair):
        queued.remove(pair)
        job, batch = pair
        single = slot not in SLOTS
        executable = batch.single if single else emu
        out = batch.out
        if not (out / "batch.started").exists():
            publish(out / "batch.started", time.time())
        with (out / (job.name + ".log")).open("xb") as stream:
            proc = subprocess.Popen(["taskset", "-c", slot, str(executable), "-i", str(job.image),
                                     "--diff", str(batch.ref), "--ram-size=256MB", "--no-snapshot"],
                                    stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT)
        run = Active(job, proc, slot, time.monotonic(), batch, slot if single else "")
        active.append(run)
        selector.register(os.pidfd_open(proc.pid), selectors.EVENT_READ, run)
        publish(out / (job.name + ".pid"), proc.pid)
        batch.event(f"START {job.name} pid={proc.pid} cpu={slot} engine={executable.name}")

    def assign():
        nonlocal last_reserved
        if not active and not queued:
            return
        unavailable = (
            {str(c) for c in range(12) if c not in os.sched_getaffinity(0)}
            if listener and hasattr(os, "sched_getaffinity") else set()
        )
        reserved = unavailable | (external.reserve(selector, {r.proc.pid for r in active}) if listener else set())
        if reserved != last_reserved:
            mask = ",".join(sorted(reserved, key=int)) or "none"
            for batch in batches:
                batch.event(f"EXTERNAL cpu={mask}")
            last_reserved = reserved
        waiting = [queued[0][0]] if queued else []
        # A promoted single cannot relinquish its P core while an external
        # process is using its home. Wait for an exit before restoring it.
        blocked = reserved.intersection(P_CPUS) or any(
            r.slot in P_CPUS and r.home in reserved for r in active)
        best = None if blocked else next_for_pcore(active, waiting, time.monotonic(), 0)
        if best:
            balance_singles(active, restore=True)
        if isinstance(best, Job):
            launch(SLOTS[0], queued[0])
        elif best:
            move(best, SLOTS[0])
        elif not any(run.slot == SLOTS[0] for run in active):
            balance_singles(active, restore=False, reserved=reserved)
        for slot, pair in e_placements(queued, active, reserved):
            launch(slot, pair)

    for batch in batches:
        enqueue(batch)
    with selectors.DefaultSelector() as selector:
        if listener:
            listener.setblocking(False)
            selector.register(listener, selectors.EVENT_READ)
        try:
            admit()
            assign()
            while active or queued:
                finished = []
                incoming = False
                for key, _ in selector.select():
                    run = key.data
                    if run is None:
                        incoming = True
                        continue
                    selector.unregister(key.fd)
                    os.close(key.fd)
                    if run is external:
                        external.exited(key.fd)
                        continue
                    run.proc.wait()
                    active.remove(run)
                    finished.append((run, time.monotonic() - run.started))
                # Refill slots before parsing potentially large PERF dumps.
                if incoming:
                    admit()
                assign()
                for run, elapsed in finished:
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
                    batch.event(f"{verdict} {name} {detail}".rstrip() + f" wall={elapsed:.2f}s")
                    batch.done += 1
                    if batch.done == len(batch.jobs):
                        batches.remove(batch)
                        batch.finish()
                        if listener:
                            show_batches(batches)
                if not active and not queued:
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
    # Older supervisors hold this lock. Standalone emulators are tracked
    # by affinity and pidfd inside the scheduling loop.
    with listener, emu.open("rb") as slots:
        fcntl.flock(slots, fcntl.LOCK_EX)
        return run_batches(emu, [], listener)


def wait(out, brief=False):
    # The supervisor holds an exclusive lock until all verdicts are published.
    with (out / "batch.jobs").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
    end = out / "batch.exit"
    events = (out / "batch.events").read_text()
    if not brief:
        print(events, end="")
    if not end.is_file():
        raise SystemExit("supervisor exited without publishing batch.exit")
    status = int(end.read_text())
    if brief:
        names = (out / "batch.jobs").read_text().splitlines()
        passed = sum((out / (name + ".verdict")).read_text().strip() == "PASS" for name in names)
        start = out / "batch.started"
        elapsed = f" wall={end.stat().st_mtime - start.stat().st_mtime:.2f}s" if start.exists() else ""
        print(f"{out} pass={passed}/{len(names)} exit={status}{elapsed}")
        for line in events.splitlines():
            if re.match(r"(?:\d\d:\d\d:\d\d )?FAIL ", line):
                print(line)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh batch directory, or previous output with --wait")
    parser.add_argument("jobs", nargs="*", type=parse_job)
    waiting = parser.add_mutually_exclusive_group()
    waiting.add_argument("--wait", action="store_true", help="block until an existing batch finishes")
    waiting.add_argument("--wait-all", action="store_true", help="wait for all batches visible at entry")
    parser.add_argument("--brief", action="store_true", help="print only totals, elapsed time and failures")
    parser.add_argument("--e-cps", type=int, default=360, help="estimated guest cycles/s on E cores")
    parser.add_argument("--single-max", type=int, default=os.environ.get("XS_SINGLE_MAX", "70000"),
                        help="maximum estimated cycles for single-core emu (0 disables)")
    args = parser.parse_args()
    out = args.output.resolve()
    if args.wait or args.wait_all:
        if args.jobs:
            parser.error("--wait takes only an output directory")
        if args.wait_all:
            from sim_monitor import live_directories
            status = 0
            for directory in live_directories(args.output):
                if not args.brief:
                    print(directory)
                status |= wait(directory, args.brief)
            return status
        return wait(out, args.brief)
    names = [job.name for job in args.jobs]
    if not names or len(names) != len(set(names)) or min(args.e_cps, args.single_max) < 0:
        parser.error("provide unique jobs and non-negative --e-cps and --single-max")
    allowed = os.sched_getaffinity(0) if hasattr(os, "sched_getaffinity") else set()
    if not hasattr(os, "pidfd_open") or not any(set(range(i, i + 4)) <= allowed for i in (0, 4, 8)):
        parser.error("requires Linux pidfds and at least one 4-CPU group in 0-3,4-7,8-11")
    emu = Path(os.environ.get("EMU_T4", Path.home() / "xs-env/XiangShan/build/emu_t4"))
    ref = Path(os.environ.get("NEMU_SO", Path.home() / "xs-env/NEMU/build/riscv64-nemu-interpreter-so"))
    if not emu.is_file() or not os.access(emu, os.X_OK) or not ref.is_file():
        parser.error("check EMU_T4 and NEMU_SO")
    single = Path(os.environ.get("EMU_SINGLE", emu.with_name("emu")))
    use_single = (args.single_max and single.is_file() and os.access(single, os.X_OK)
                  and not single.samefile(emu))
    if args.single_max and "EMU_SINGLE" in os.environ and not use_single:
        parser.error("EMU_SINGLE must be executable and distinct from EMU_T4")
    for job in args.jobs:
        if not job.image.is_file():
            parser.error(f"missing image: {job.image}")
    out.mkdir()
    plan = dict(emu=str(emu.resolve()), ref=str(ref.resolve()), e_cps=args.e_cps,
                single=str(single.resolve()) if use_single else None, single_max=args.single_max,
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
    return wait(out, args.brief)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--serve":
        sys.exit(serve(socket.socket(fileno=int(sys.argv[2])), Path(sys.argv[3])))
    sys.exit(main())

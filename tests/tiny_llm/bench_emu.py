"""Compare two emulators on an identical Tiny-LLM prefix with DiffTest."""
import argparse
import os
from pathlib import Path
import re
import resource
import statistics
import subprocess
import time


def memory_env(label):
    env = os.environ.copy()
    key = "glibc.malloc.hugetlb"
    options = [item for item in env.get("GLIBC_TUNABLES", "").split(":")
               if item and item.partition("=")[0] != key]
    options.append(f"{key}={int(label == 'B')}")
    env["GLIBC_TUNABLES"] = ":".join(options)
    return env


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def progress(log, cycles):
    number = r"(\d{1,3}(?:,\d{3})+|\d+)"
    counts = re.findall(rf"instrCnt\s*=\s*{number},\s*cycleCnt\s*=\s*{number}(?=,\s|\s|$)", log)
    if (len(counts) != 1 or log.count("Difftest enabled") != 1 or
            log.count("EXCEEDING CYCLE/INSTR LIMIT") != 1 or
            re.search(r"FAIL|ABORT|different at pc|HIT .*TRAP|MODEL_PASS", log)):
        raise ValueError("expected one cycle-limited DiffTest run")
    starts = re.findall(r"^MODEL_BEGIN ([0-3])$", log, re.M)
    if len(starts) != 1:
        raise ValueError("expected one MODEL_BEGIN; increase --cycles for startup")
    instructions, actual = (int(x.replace(",", "")) for x in counts[0])
    if actual != cycles or instructions <= 0:
        raise ValueError(f"unexpected progress: {instructions} instructions in {actual} cycles")
    return starts[0], instructions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "image", "reference", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--cycles", type=int, default=22000)
    parser.add_argument("--compare-thp", action="store_true",
                        help="compare glibc malloc huge pages off vs on with one emulator")
    args = parser.parse_args()
    if args.cycles <= 0:
        parser.error("--cycles must be positive")
    if args.compare_thp and not args.baseline.samefile(args.candidate):
        parser.error("--compare-thp requires identical emulator paths")
    args.output.mkdir()
    common = ["-i", str(args.image), "--ram-size=256MB", "--no-snapshot",
              f"--diff={args.reference.resolve()}", "-C", str(args.cycles)]
    samples = {"A": [], "B": []}
    expected = None
    for index, label in enumerate("ABBA"):
        exe = args.baseline if label == "A" else args.candidate
        path = args.output / f"{index}-{label}.log"
        with path.open("wb") as stream:
            cpu_start = child_cpu()
            start = time.monotonic()
            with subprocess.Popen([str(exe.resolve()), *common], stdout=stream,
                                  stderr=subprocess.STDOUT,
                                  env=memory_env(label) if args.compare_thp else None) as proc:
                huge = ""
                if args.compare_thp:
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        rollup = Path(f"/proc/{proc.pid}/smaps_rollup")
                        try:
                            huge = next(line for line in rollup.read_text().splitlines()
                                        if line.startswith("AnonHugePages:"))
                        except (OSError, StopIteration):
                            huge = "AnonHugePages unavailable"
                if proc.wait():
                    raise subprocess.CalledProcessError(proc.returncode, proc.args)
            elapsed = time.monotonic() - start
            cpu_seconds = child_cpu() - cpu_start
        state = progress(path.read_text(errors="replace"), args.cycles)
        if expected is not None and state != expected:
            raise ValueError(f"{path}: {state} differs from {expected}")
        expected = state
        samples[label].append(elapsed)
        print(f"{label} backend={state[0]} instret={state[1]} seconds={elapsed:.3f} "
              f"cycles/s={args.cycles / elapsed:.2f} cpu_seconds={cpu_seconds:.3f} "
              f"avg_cores={cpu_seconds / elapsed:.2f} {huge}".rstrip(), flush=True)
    a, b = (statistics.mean(samples[key]) for key in ("A", "B"))
    print(f"prefix speedup={a/b:.4f}x")


if __name__ == "__main__":
    main()

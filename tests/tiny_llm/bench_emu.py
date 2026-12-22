"""Compare two emulators on an identical Tiny-LLM prefix with DiffTest."""
import argparse
from pathlib import Path
import re
import statistics
import subprocess
import time


def progress(log, cycles):
    counts = re.findall(r"instrCnt\s*=\s*([\d,]+),\s*cycleCnt\s*=\s*([\d,]+)", log)
    if (len(counts) != 1 or log.count("Difftest enabled") != 1 or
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
    args = parser.parse_args()
    if args.cycles <= 0:
        parser.error("--cycles must be positive")
    args.output.mkdir()
    common = ["-i", str(args.image), "--ram-size=256MB", "--no-snapshot",
              f"--diff={args.reference.resolve()}", "-C", str(args.cycles)]
    samples = {"A": [], "B": []}
    expected = None
    for index, label in enumerate("ABBA"):
        exe = args.baseline if label == "A" else args.candidate
        path = args.output / f"{index}-{label}.log"
        with path.open("wb") as stream:
            start = time.monotonic()
            subprocess.run([str(exe.resolve()), *common], stdout=stream,
                           stderr=subprocess.STDOUT, check=True)
            elapsed = time.monotonic() - start
        state = progress(path.read_text(errors="replace"), args.cycles)
        if expected is not None and state != expected:
            raise ValueError(f"{path}: {state} differs from {expected}")
        expected = state
        samples[label].append(elapsed)
        print(f"{label} backend={state[0]} instret={state[1]} seconds={elapsed:.3f} "
              f"cycles/s={args.cycles / elapsed:.2f}", flush=True)
    a, b = (statistics.mean(samples[key]) for key in ("A", "B"))
    print(f"prefix speedup={a/b:.4f}x")


if __name__ == "__main__":
    main()

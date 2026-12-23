"""Summarize the counter, accumulator and projection logs from one Linux batch."""
import argparse
from pathlib import Path
import sys

from check_finals import MARKERS, check

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests/tiny_llm"))
try:
    from check_kernel_pair import recurrence
finally:
    sys.path.pop(0)


def summary(batch):
    results = {}
    for name in ("counter", "acc_chain", "stories"):
        text = (batch / f"{name}.log").read_text(errors="replace")
        values = check(name, text)
        begin, passed, end = "Difftest enabled", MARKERS[name], "HIT GOOD TRAP"
        if (not values or any(text.count(marker) != 1 for marker in (begin, passed, end))
                or not text.index(begin) < text.index(passed) < text.index(end)):
            raise ValueError(f"incomplete {name} measurements")
        results[name] = values
    lines = [f"{key}={value}" for key, value in results["counter"].items()]
    for tag, pairs in results["acc_chain"].items():
        lines.append(f"{tag}_MEDIAN_CYCLES_PER_OP={recurrence(pairs):.6f}")
    replay = results["stories"]
    lines.extend(f"{key}={value}" for key, value in replay.items())
    for baseline in ("RVV_WIDE", "VDOTACC_8"):
        speedup = replay[f"REPLAY_BENCH_{baseline}_CYCLES"] / replay["REPLAY_BENCH_VDOT16ACC_CYCLES"]
        lines.append(f"REPLAY_VDOT16ACC_VS_{baseline}={speedup:.4f}x")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    args = parser.parse_args()
    try:
        print(summary(args.batch))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

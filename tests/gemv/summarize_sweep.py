"""Validate paired GEMV runs and report ratios of cycle totals."""
from pathlib import Path
import re
from statistics import mean
import sys


def read_samples(log):
    text = log.read_text(errors="replace")
    if "AB_PASS" not in text or "HIT GOOD TRAP" not in text or re.search(
        r"HIT BAD TRAP|ABORT|FAIL|different at pc", text
    ):
        raise ValueError("guest or DiffTest failed")
    rows = [list(map(int, row)) for row in re.findall(
        r"AB (\d+) (\d+) (\d+) (\d+) (\d+)", text
    )]
    if [r[0] for r in rows] != list(range(6)) or any(min(r[1:]) <= 0 for r in rows):
        raise ValueError("missing, duplicate or invalid samples")
    return rows


VARIANTS = {
    "grouped": ("m2", "m4", "m8"),
    "fine": ("b100", "b200", "b110", "b210", "b410", "b401", "b411"),
    "rows": ("rows0", "rows1", "rows2", "rows3", "lag1", "lag2", "lag3"),
    "direct": ("20261222", "20261127", "20261219"),
    "loads": ("l0s0", "l0s1", "l1s0", "l1s1", "l2s0", "l2s1", "eight"),
    "timing": ("p0s0", "p1s0", "p2s0", "p0s1", "p1s1", "p0s2", "p1s2"),
}


def report(root, mode="loads"):
    failed = False
    print("variant old_cycles new_cycles old_instret new_instret speedup wins")
    for name in VARIANTS[mode]:
        try:
            rows = read_samples(root / name / "run.log")
        except (ValueError, OSError) as exc:
            print(name, "FAIL", exc)
            failed = True
            continue
        _, base, new, old_i, new_i = zip(*rows)
        wins = sum(b > a for b, a in zip(base, new))
        print(name, *(f"{mean(col):.2f}" for col in (base, new, old_i, new_i)),
              f"{sum(base)/sum(new):.4f}", f"{wins}/6")
    return failed


if __name__ == "__main__":
    sys.exit(report(Path(sys.argv[1]), *sys.argv[2:]))

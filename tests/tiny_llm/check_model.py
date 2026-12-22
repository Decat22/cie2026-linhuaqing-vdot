"""Validate standalone model runs and report only complete comparisons."""
from pathlib import Path
import re
import sys
from oracle import generate, weights


def report(root):
    tokens = " ".join(str(tok) for tok, _ in generate(weights()))
    rows = []
    for i, name in enumerate(("scalar", "rvv", "vdot", "vdotacc")):
        s = (root / (name + ".log")).read_text(errors="replace")
        rc = (root / (name + ".exit")).read_text().strip()
        if rc != "0" or "HIT GOOD TRAP" not in s or re.search(r"FAIL|ABORT|HIT BAD TRAP|different at pc", s):
            raise ValueError(f"{name}: incomplete or failed DiffTest")
        if f"MODEL_BEGIN {i}\n" not in s or f"TOKENS {tokens}\n" not in s:
            raise ValueError(f"{name}: backend or generation mismatch")
        measurements = re.findall(r"MODEL_PASS (\d+) (\d+) (\d+)", s)
        if len(measurements) != 1 or int(measurements[0][0]) != i:
            raise ValueError(f"{name}: invalid measurement")
        _, c, n = map(int, measurements[0])
        if min(c, n) <= 0:
            raise ValueError(f"{name}: invalid counters")
        rows.append((name, c, n))
    print("backend cycles instret speedup_vs_rvv")
    for name, c, n in rows:
        print(name, c, n, f"{rows[1][1]/c:.4f}")


if __name__ == "__main__":
    report(Path(sys.argv[1]))

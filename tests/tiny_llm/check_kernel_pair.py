"""Validate a complete paired kernel DiffTest run before comparing cycles."""
import argparse
from pathlib import Path
import re


def compare(text, rc, tag):
    if tag not in ("SUM_PAIR", "PAIR"):
        raise ValueError("unknown pair")
    if rc.strip() != "0" or re.search(r"FAIL|ABORT|HIT BAD TRAP|different at pc", text):
        raise ValueError("failed run")
    begin, end = "Difftest enabled", "HIT GOOD TRAP"
    if text.count(begin) != 1 or text.count(end) != 1:
        raise ValueError("invalid DiffTest or trap count")
    shapes = (64, 128) if tag == "PAIR" else (64,)
    lines = [s for s in text.splitlines() if s.startswith(("PAIR", "SUM_PAIR"))
             or begin in s or end in s]
    if (len(lines) != 8 * len(shapes) + 3 or begin not in lines[0]
            or lines[-2] != tag + "_PASS" or end not in lines[-1]):
        raise ValueError("incomplete or out-of-order run")
    totals = {}
    samples = iter(lines[1:-2])
    for k in shapes:
        base = candidate = 0
        prefix = f"PAIR {k}" if tag == "PAIR" else tag
        for i in range(8):
            match = re.fullmatch(rf"{prefix} {i} ([1-9][0-9]*) ([1-9][0-9]*)", next(samples))
            if not match:
                raise ValueError(f"invalid {prefix} sample {i}")
            a, b = map(int, match.groups())
            base += a
            candidate += b
        totals[k] = base, candidate
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", choices=["SUM_PAIR", "PAIR"])
    parser.add_argument("log", type=Path)
    parser.add_argument("exit_file", type=Path)
    args = parser.parse_args()
    rows = compare(args.log.read_text(errors="replace"), args.exit_file.read_text(), args.tag)
    for k, (a, b) in rows.items():
        print(f"{args.tag} K={k} n=8 base_mean={a/8:.3f} candidate_mean={b/8:.3f} "
              f"speedup={a/b:.4f}x cycle_reduction={1-b/a:.2%}")

"""Validate a complete paired kernel DiffTest run before comparing cycles."""
import argparse
from pathlib import Path
import re
from statistics import median

TAGS = ("SUM_PAIR", "PAIR", "ACC_CHAIN", "RVV_QK", "PANEL")
SHAPES = {"PAIR": (64, 128), "PANEL": (16, 8)}


def samples(text, rc, tag):
    if tag not in TAGS:
        raise ValueError("unknown pair")
    if rc.strip() != "0" or re.search(r"FAIL|ABORT|HIT BAD TRAP|different at pc", text):
        raise ValueError("failed run")
    begin, end = "Difftest enabled", "HIT GOOD TRAP"
    if text.count(begin) != 1 or text.count(end) != 1:
        raise ValueError("invalid DiffTest or trap count")
    passed = "SCORES_PASS" if tag == "RVV_QK" else tag + "_PASS"
    prefixes = tuple(f"{tag} {n}" for n in SHAPES[tag]) if tag in SHAPES else (tag,)
    lines = [s for s in text.splitlines() if s.startswith(TAGS + ("SCORES", "QK "))
             or begin in s or end in s]
    if (len(lines) != 8 * len(prefixes) + 3 or begin not in lines[0]
            or lines[-2] != passed or end not in lines[-1]):
        raise ValueError("incomplete or out-of-order run")
    rows = iter(lines[1:-2])
    result = {}
    for prefix in prefixes:
        result[prefix] = []
        for i in range(1, 9) if tag == "RVV_QK" else range(8):
            match = re.fullmatch(rf"{prefix} {i} ([1-9][0-9]*) ([1-9][0-9]*)", next(rows))
            if not match:
                raise ValueError(f"invalid {prefix} sample {i}")
            result[prefix].append(tuple(map(int, match.groups())))
    return result


def compare(text, rc, tag):
    if tag not in ("SUM_PAIR", *SHAPES):
        raise ValueError("expected a fixed-size kernel")
    return {int(prefix.split()[1]) if tag in SHAPES else 64:
            tuple(map(sum, zip(*pairs)))
            for prefix, pairs in samples(text, rc, tag).items()}


def recurrence(pairs):
    return median((long - short) / 32 for short, long in pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", choices=TAGS)
    parser.add_argument("log", type=Path)
    parser.add_argument("exit_file", type=Path)
    args = parser.parse_args()
    log, rc = args.log.read_text(errors="replace"), args.exit_file.read_text()
    if args.tag == "ACC_CHAIN":
        print(f"ACC_CHAIN median_cycles_per_op={recurrence(samples(log, rc, args.tag)[args.tag]):.6f}")
        raise SystemExit
    if args.tag == "RVV_QK":
        for n, (a, b) in enumerate(samples(log, rc, args.tag)[args.tag], 1):
            print(f"RVV_QK prefix={n} base_mean={a/4:.2f} candidate_mean={b/4:.2f} speedup={a/b:.4f}x")
        raise SystemExit
    rows = compare(log, rc, args.tag)
    for k, (a, b) in rows.items():
        axis = "bytes_per_row_chunk" if args.tag == "PANEL" else "K"
        print(f"{args.tag} {axis}={k} n=8 base_mean={a/8:.3f} candidate_mean={b/8:.3f} "
              f"speedup={a/b:.4f}x cycle_reduction={1-b/a:.2%}")

"""Check one complete Stories projection replay with DiffTest enabled."""
import argparse
from pathlib import Path
import re

BACKENDS = ("RVV_WIDE", "VDOTACC_8", "VDOT16ACC")


def check(text, status):
    if status.strip() != "0" or re.search(r"FAIL|ABORT|HIT BAD TRAP|different at pc", text):
        raise ValueError("replay failed")
    begin = "Difftest enabled"
    end = "HIT GOOD TRAP"
    markers = [line for line in text.splitlines()
               if begin in line or end in line or "STORIES_" in line]
    if (text.count(begin) != 1 or text.count(end) != 1 or len(markers) != 3
            or begin not in markers[0] or markers[1] != "STORIES_PROJECTIONS_PASS 36"
            or end not in markers[2]):
        raise ValueError("missing, repeated or out-of-order replay markers")


def measurements(text):
    """Full Linux runs additionally require both counters for each backend."""
    check(text, "0")
    start = text.index("Difftest enabled")
    end = text.index("STORIES_PROJECTIONS_PASS 36")
    expected = {f"REPLAY_BENCH_{backend}_{metric}" for backend in BACKENDS
                for metric in ("CYCLES", "INSTRET")}
    values = {}
    for match in re.finditer(r"^REPLAY_BENCH_[^\r\n]*", text, re.M):
        key, _, value = match[0].partition("=")
        if (key not in expected or key in values or not re.fullmatch("[1-9][0-9]*", value)
                or not start < match.start() < end):
            raise ValueError(f"invalid or repeated replay counter {key}")
        values[key] = int(value)
    if expected != values.keys():
        raise ValueError(f"missing replay counters: {sorted(expected - values.keys())}")
    return values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("exit_file", type=Path)
    args = parser.parse_args()
    check(args.log.read_text(errors="replace"), args.exit_file.read_text())
    print("Verified 36 projections")

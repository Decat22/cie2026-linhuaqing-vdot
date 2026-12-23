"""Validate the randomized run against the requested count and retain its seed."""
import argparse
from pathlib import Path
import re
import sys

from check_finals import check


def summary(text, count, seed, rc):
    print("===== CIE2026 PHASE3.5 RANDOM TEST SUMMARY =====")
    print(f"CASE_COUNT={count}\nSEED={seed}\nEMU_EXIT={rc}")
    for line in text.splitlines():
        if line.startswith(("RESULT_MISMATCH_COUNT=", "UPPER_NOT_CLEARED_COUNT=",
                            "RANDOM_ALL_PASS_", "RANDOM_FAIL")) or "TRAP at pc" in line:
            print(line)
    try:
        if rc or re.findall(r"^CASE_COUNT=(\d+)$", text, re.M) != [str(count)]:
            raise ValueError("unexpected case count or simulator exit code")
        check("random", text)
    except ValueError as exc:
        print("RANDOM_TEST_VERDICT=FAIL")
        print(exc)
        print("\n".join(re.findall(r"^(?:MISMATCH|UPPER_NOT_CLEARED) idx=.*$", text, re.M)[:20]))
        return 1
    print("RANDOM_TEST_VERDICT=PASS")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("count", type=int)
    parser.add_argument("seed", type=int)
    parser.add_argument("rc", type=int)
    args = parser.parse_args()
    sys.exit(summary(args.log.read_text(errors="replace"), args.count, args.seed, args.rc))

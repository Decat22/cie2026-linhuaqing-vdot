"""Check one complete Stories projection replay with DiffTest enabled."""
import argparse
from pathlib import Path
import re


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("exit_file", type=Path)
    args = parser.parse_args()
    check(args.log.read_text(errors="replace"), args.exit_file.read_text())
    print("Verified 36 projections on both backends")

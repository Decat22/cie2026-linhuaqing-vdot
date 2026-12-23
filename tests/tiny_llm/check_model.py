"""Validate cold-start runs. Standalone NEMU counters are not RTL cycles."""
from pathlib import Path
import re
from oracle import generate, weights

BACKENDS = ("scalar", "rvv", "vdot", "vdotacc")


def validate(text, rc, backend, tokens, *, rtl=True, require_diff=True):
    if rc != "0" or text.count("HIT GOOD TRAP") != 1 or re.search(
            r"FAIL|ABORT|HIT BAD TRAP|different at pc|HIT GOOD TRAP at pc\s*=\s*0x0*[eE]\b", text):
        raise ValueError("incomplete or failed run")
    if rtl and require_diff and text.count("Difftest enabled") != 1:
        raise ValueError("missing or repeated DiffTest startup")
    records = [line for line in text.splitlines()
               if line.startswith(("MODEL_", "TOKENS"))]
    if len(records) != 3 or records[:2] != [f"MODEL_BEGIN {backend}", f"TOKENS {tokens}"]:
        raise ValueError("backend or generation mismatch")
    match = re.fullmatch(rf"MODEL_PASS {backend} (\d+) (\d+)", records[2])
    if not match or min(map(int, match.groups())) <= 0:
        raise ValueError("invalid measurement")
    return tuple(map(int, match.groups()))


def report(root, *, rtl=True, backends=BACKENDS, require_diff=True):
    tokens = " ".join(str(tok) for tok, _ in generate(weights()))
    rows = []
    selected = tuple(backends)
    if not selected or len(set(selected)) != len(selected) or any(
            name not in BACKENDS for name in selected):
        raise ValueError("backends must be a non-empty unique subset of " + ", ".join(BACKENDS))
    for name in selected:
        i = BACKENDS.index(name)
        s = (root / (name + ".log")).read_text(errors="replace")
        rc = (root / (name + ".exit")).read_text().strip()
        try:
            rows.append((name, *validate(s, rc, i, tokens, rtl=rtl,
                                         require_diff=require_diff)))
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
    if not rtl:
        print("NEMU functional checks passed for", *selected)
        return
    print("backend cycles instret speedup_vs_rvv")
    for name, c, n in rows:
        rvv_cycles = next((rc for rn, rc, _ in rows if rn == "rvv"), None)
        speedup = f"{rvv_cycles/c:.4f}" if rvv_cycles is not None else "n/a"
        print(name, c, n, speedup)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--standalone", action="store_true")
    parser.add_argument("--backends", nargs="+", choices=BACKENDS, default=BACKENDS)
    parser.add_argument("--no-diff", action="store_true",
                        help="accept an RTL run performed without NEMU DiffTest")
    args = parser.parse_args()
    report(args.root, rtl=not args.standalone, backends=args.backends,
           require_diff=not args.no_diff)

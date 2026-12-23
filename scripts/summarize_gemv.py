"""Validate a six-tier GEMV run and summarize samples from that image alone."""
import argparse
from pathlib import Path

from check_finals import check, GEMV_TIERS


def summary(text):
    data = check("gemv", text)
    if tuple(data) != GEMV_TIERS:
        raise ValueError("expected a complete six-tier run")
    lines = ["===== STEP9 INT8 6-TIER GEMV (16x64) SUMMARY =====",
             "STATUS=GEMV_ALL_PASS (DiffTest, HIT GOOD TRAP)"]
    for name, row in data.items():
        lines.append("")
        for metric, values in row.items():
            lines.append(f"{name}_{metric}={values}  AVG={sum(values)/len(values):.2f}")
    lines.append("")
    for i, name in enumerate(GEMV_TIERS[3:], 3):
        for base in GEMV_TIERS[:i]:
            ratio = sum(data[base]["CYCLES"]) / sum(data[name]["CYCLES"])
            lines.append(f"SPEEDUP_{name}_VS_{base}={ratio:.4f}x")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    try:
        print(summary(args.log.read_text(errors="replace")))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

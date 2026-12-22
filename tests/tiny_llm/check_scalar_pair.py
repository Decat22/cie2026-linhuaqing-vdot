"""Validate that two scalar RTL runs came from distinct intended builds."""
from pathlib import Path
import argparse
import hashlib

from check_model import validate
from oracle import generate, weights


def read_config(root):
    fields = dict(line.split("=", 1) for line in
                  (root / "build-config.txt").read_text().splitlines())
    if fields.get("SCALAR_TILE") not in ("0", "2", "4", "8"):
        raise ValueError(f"{root}: invalid SCALAR_TILE build config")
    return fields["SCALAR_TILE"]


def scalar_image(root):
    return hashlib.sha256((root / "scalar.bin").read_bytes()).hexdigest()


def check_pair(baseline, candidate, expected_tile="4", *, candidate_no_diff=False):
    base_cfg, cand_cfg = read_config(baseline), read_config(candidate)
    if (base_cfg, cand_cfg) != ("0", str(expected_tile)) or expected_tile == "0":
        raise ValueError(f"expected baseline SCALAR_TILE=0 and candidate SCALAR_TILE={expected_tile}")
    base_hash, cand_hash = scalar_image(baseline), scalar_image(candidate)
    if base_hash == cand_hash:
        raise ValueError("scalar images are byte-identical; comparison is invalid")

    tokens = " ".join(str(tok) for tok, _ in generate(weights()))
    results = []
    for index, root in enumerate((baseline, candidate)):
        log = (root / "scalar.log").read_text(errors="replace")
        rc = (root / "scalar.exit").read_text().strip()
        results.append(validate(log, rc, 0, tokens,
                               require_diff=not (candidate_no_diff and index == 1)))
    return base_hash, cand_hash, results[0], results[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--tile", choices=("2", "4", "8"), default="4")
    parser.add_argument("--candidate-no-diff", action="store_true",
                        help="validate candidate screening run without DiffTest")
    args = parser.parse_args()
    bh, ch, base, cand = check_pair(args.baseline, args.candidate, args.tile,
                                    candidate_no_diff=args.candidate_no_diff)
    print("baseline_sha256", bh)
    print("candidate_sha256", ch)
    print("cycles baseline={} candidate={} delta={}".format(base[0], cand[0], cand[0] - base[0]))
    print("instret baseline={} candidate={} delta={}".format(base[1], cand[1], cand[1] - base[1]))
    print("SCALAR_PAIR_PASS")

"""Validate that two scalar RTL runs came from distinct intended builds."""
from pathlib import Path
import argparse
import hashlib

from check_model import validate
from oracle import generate, weights


def read_config(root):
    fields = dict(line.split("=", 1) for line in
                  (root / "build-config.txt").read_text().splitlines())
    if fields.get("SCALAR_TILE4") not in ("0", "1"):
        raise ValueError(f"{root}: invalid SCALAR_TILE4 build config")
    return fields["SCALAR_TILE4"]


def scalar_image(root):
    return hashlib.sha256((root / "scalar.bin").read_bytes()).hexdigest()


def check_pair(baseline, candidate):
    base_cfg, cand_cfg = read_config(baseline), read_config(candidate)
    if (base_cfg, cand_cfg) != ("0", "1"):
        raise ValueError("expected baseline SCALAR_TILE4=0 and candidate SCALAR_TILE4=1")
    base_hash, cand_hash = scalar_image(baseline), scalar_image(candidate)
    if base_hash == cand_hash:
        raise ValueError("scalar images are byte-identical; comparison is invalid")

    tokens = " ".join(str(tok) for tok, _ in generate(weights()))
    results = []
    for root in (baseline, candidate):
        log = (root / "scalar.log").read_text(errors="replace")
        rc = (root / "scalar.exit").read_text().strip()
        results.append(validate(log, rc, 0, tokens))
    return base_hash, cand_hash, results[0], results[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    bh, ch, base, cand = check_pair(args.baseline, args.candidate)
    print("baseline_sha256", bh)
    print("candidate_sha256", ch)
    print("cycles baseline={} candidate={} delta={}".format(base[0], cand[0], cand[0] - base[0]))
    print("instret baseline={} candidate={} delta={}".format(base[1], cand[1], cand[1] - base[1]))
    print("SCALAR_PAIR_PASS")

"""Compare grouped INT8 projections on identical FP32-generated contexts."""
import argparse
from pathlib import Path

import numpy as np

from reference import infer, load, quantize


def grouped(weights, group=0, bypass=None):
    """Quantize static weights once. Short final groups use zero padding."""
    tables = {}
    for name in ("q", "k", "v", "o", "up", "gate", "down", "embedding"):
        matrices = [weights[name]] if name == "embedding" else weights[name]
        for matrix in matrices:
            width = (group.get(name) if isinstance(group, dict) else group) or matrix.shape[1]
            pad = -matrix.shape[1] % width
            packed = np.pad(matrix, ((0, 0), (0, pad))).reshape(len(matrix), -1, width)
            q, scale = quantize(packed)
            tables[matrix.ctypes.data] = name, width, pad, q.astype(np.int32), scale

    def linear(matrix, x):
        name, width, pad, q, scale = tables[matrix.ctypes.data]
        if name == bypass:
            return matrix @ x
        activation = np.pad(x, (0, pad)) if pad else x
        a, factor = quantize(activation.reshape(-1, width))
        partial = np.einsum("mgk,gk->mg", q, a, dtype=np.int32)
        return (partial.astype(np.float32) * scale * factor).sum(axis=1)

    return linear


def evaluate(weights, steps):
    original = np.stack(list(infer(weights, steps)))
    ids = original.argmax(axis=1)
    inputs = [1, *ids[:-1]]
    print("variant range top1_count rmse first_mismatch fp32_winner_margin_at_62")
    for name, group, bypass in [("row", 0, None), ("g32", 32, None), ("g16", 16, None),
                                ("down64", {"down": 64}, None),
                                ("down32", {"down": 32}, None),
                                ("down16", {"down": 16}, None),
                                *[("fp_"+key, 0, key) for key in
                                  ("q", "k", "v", "o", "up", "gate", "down", "embedding")]]:
        result = np.stack(list(infer(weights, steps, grouped(weights, group, bypass), inputs)))
        for start, stop in [(0, 128), (128, steps)]:
            if start >= stop:
                continue
            mismatch = np.flatnonzero(result[start:stop].argmax(axis=1) != ids[start:stop])
            rmse = np.sqrt(np.mean((result[start:stop]-original[start:stop])**2))
            margin = result[61, ids[61]] - np.delete(result[61], ids[61]).max()
            print(name, f"{start+1}-{stop}", stop-start-len(mismatch), f"{rmse:.7f}",
                  start+1+mismatch[0] if len(mismatch) else "-",
                  f"{margin:.6f}" if start == 0 else "-", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--steps", type=int, choices=range(128, 513), metavar="128..512", default=512)
    args = parser.parse_args()
    evaluate(load(args.checkpoint), args.steps)

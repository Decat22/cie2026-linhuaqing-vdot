"""Stories260K inference with FP32 state and optional W8A8 linear layers."""
import argparse
import hashlib
from pathlib import Path
import struct

import numpy as np

SHA256 = "b0a507e7ad0f626624f17112325e66691f9076d622e1d3274d103d00299f2696"
SHAPES = {
    "embedding": (512, 64), "att": (5, 64),
    "q": (5, 64, 64), "k": (5, 32, 64), "v": (5, 32, 64),
    "o": (5, 64, 64), "ffn": (5, 64),
    "up": (5, 172, 64), "down": (5, 64, 172), "gate": (5, 172, 64),
    "final": (64,), "legacy_rope": (512, 8),
}


def load(path):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("unexpected Stories260K checkpoint")
    if struct.unpack_from("<7i", raw) != (64, 172, 5, 8, 4, 512, 512):
        raise ValueError("unexpected architecture")
    offset = 28
    weights = {}
    for name, shape in SHAPES.items():
        tensor = np.frombuffer(raw, "<f4", int(np.prod(shape)), offset).reshape(shape)
        weights[name] = tensor
        offset += tensor.nbytes
    if offset != len(raw):
        raise ValueError("wrong tensor layout")
    return weights


def quantize(x):
    peak = np.max(np.abs(x), axis=-1)
    scale = np.where(peak == 0, np.float32(1), peak / np.float32(127))
    return np.rint(x / scale[..., None]).clip(-127, 127).astype(np.int8), scale


def w8a8(w, x):
    qw, sw = quantize(w)
    qx, sx = quantize(x)
    return (qw.astype(np.int32) @ qx.astype(np.int32)).astype(np.float32) * sw * sx


def norm(x, weight):
    return weight * (x / np.sqrt(np.mean(x*x) + np.float32(1e-5)))


def rotate(x, pos):
    phase = np.array([1, .1, .01, .001], np.float32) * pos
    a, b = x.reshape(-1, 4, 2).transpose(2, 0, 1)
    c, s = np.cos(phase), np.sin(phase)
    return np.stack((a*c - b*s, a*s + b*c), axis=-1).reshape(-1, 8)


def infer(w, steps, linear=np.matmul, inputs=None, *, prefix=None):
    """Greedy from BOS or a supplied prefix, or teacher force every input."""
    if not 1 <= steps <= 512 or (inputs is not None and len(inputs) != steps):
        raise ValueError("invalid context length")
    if prefix is not None and (inputs is not None or not 1 <= len(prefix) <= steps):
        raise ValueError("invalid greedy prefix")
    keys, values = np.empty((2, 5, steps, 4, 8), np.float32)
    token = 1
    for pos in range(steps):
        if inputs is not None:
            token = inputs[pos]
        elif prefix is not None and pos < len(prefix):
            token = prefix[pos]
        if not 0 <= token < 512:
            raise ValueError("invalid token")
        x = w["embedding"][token].copy()
        for layer in range(5):
            h = norm(x, w["att"][layer])
            q = rotate(linear(w["q"][layer], h), pos)
            keys[layer, pos] = rotate(linear(w["k"][layer], h), pos)
            values[layer, pos] = linear(w["v"][layer], h).reshape(4, 8)
            k = keys[layer, :pos+1].repeat(2, axis=1)
            v = values[layer, :pos+1].repeat(2, axis=1)
            score = (k*q).sum(axis=2) / np.sqrt(np.float32(8))
            prob = np.exp(score - score.max(axis=0))
            prob /= prob.sum(axis=0)
            context = (v * prob[..., None]).sum(axis=0).reshape(64)
            x += linear(w["o"][layer], context)
            h = norm(x, w["ffn"][layer])
            up = linear(w["up"][layer], h)
            gate = linear(w["gate"][layer], h)
            x += linear(w["down"][layer], (up / (1 + np.exp(-up))) * gate)
        logits = linear(w["embedding"], norm(x, w["final"]))
        if not np.isfinite(logits).all():
            raise ValueError("nonfinite logits")
        token = int(logits.argmax())
        yield logits


def evaluate(w, steps):
    ref = np.stack(list(infer(w, steps)))
    ids = ref.argmax(axis=1)
    forced = np.stack(list(infer(w, steps, w8a8, [1, *ids[:-1]])))
    free = np.stack(list(infer(w, steps, w8a8)))
    print("FP32 greedy", *ids)
    print("W8A8 greedy", *free.argmax(axis=1))
    differences = np.flatnonzero(free.argmax(axis=1) != ids)
    print("first greedy divergence (1-based)", int(differences[0])+1 if differences.size else "none")
    print("same-context mismatches (1-based)", *(np.flatnonzero(forced.argmax(axis=1) != ids)+1))
    print("same-context top1", int((forced.argmax(axis=1) == ids).sum()), "/", steps)
    print("same-context logit RMSE", float(np.sqrt(np.mean((forced-ref)**2))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--steps", type=int, default=32)
    args = parser.parse_args()
    evaluate(load(args.checkpoint), args.steps)

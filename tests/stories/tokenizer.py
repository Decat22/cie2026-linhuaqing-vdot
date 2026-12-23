"""Decode Stories260K generations side by side using llama2.c's tok512.bin."""
import argparse
import heapq
from itertools import zip_longest
import math
from pathlib import Path
import struct
import textwrap

import numpy as np

from ablate import grouped
from reference import infer, load


class Tokenizer:
    BOS, EOS = 1, 2

    def __init__(self, path):
        data = Path(path).read_bytes()
        if len(data) < 4:
            raise ValueError("missing token length limit")
        limit, = struct.unpack_from("<I", data)
        self.vocab, self.scores = [], []
        offset = 4
        for _ in range(512):
            if offset + 8 > len(data):
                raise ValueError("truncated token header")
            score, length = struct.unpack_from("<fI", data, offset)
            offset += 8
            if not (0 < length <= limit and offset + length <= len(data) and math.isfinite(score)):
                raise ValueError("invalid token record")
            self.vocab.append(data[offset:offset + length].decode("utf-8"))
            self.scores.append(score)
            offset += length
        self.index = {piece: i for i, piece in enumerate(self.vocab)}
        if offset != len(data) or len(self.index) != 512 or " " not in self.index:
            raise ValueError("invalid tok512 vocabulary")
        if self.vocab[3:259] != [f"<0x{i:02X}>" for i in range(256)]:
            raise ValueError("incorrect byte fallback table")

    def encode(self, text, *, bos=True, eos=False):
        ids = [self.BOS] if bos else []
        if text:
            ids.append(self.index[" "])
        for c in text:
            if c in self.index:
                ids.append(self.index[c])
            else:
                ids.extend(v + 3 for v in c.encode("utf-8"))
        # Merge by score, breaking ties at the leftmost occurrence. Only
        # the two neighbours of a new token can acquire new candidates.
        n = len(ids)
        prev = list(range(-1, n-1))
        nxt = list(range(1, n+1))
        pairs = []

        def enqueue(i):
            if i >= 0 and nxt[i] < n:
                j = nxt[i]
                k = self.index.get(self.vocab[ids[i]] + self.vocab[ids[j]])
                if k is not None:
                    heapq.heappush(pairs, (-self.scores[k], i, j, ids[i], ids[j], k))

        for i in range(n-1):
            enqueue(i)
        while pairs:
            _, i, j, a, b, merged = heapq.heappop(pairs)
            if ids[i] != a or ids[j] != b or nxt[i] != j:
                continue
            ids[i], ids[j] = merged, None
            nxt[i] = nxt[j]
            if nxt[i] < n:
                prev[nxt[i]] = i
            enqueue(prev[i])
            enqueue(i)
        if eos:
            ids.append(self.EOS)
        return [token for token in ids if token is not None]

    def decode(self, ids):
        raw = bytearray()
        previous = self.BOS
        for token in ids:
            if not 0 <= token < len(self.vocab):
                raise ValueError("invalid token ID")
            if token == self.EOS:
                break
            if 3 <= token < 259:
                raw.append(token - 3)
            elif token != self.BOS:
                piece = self.vocab[token]
                if previous == self.BOS and piece.startswith(" "):
                    piece = piece[1:]
                raw.extend(piece.encode("utf-8"))
            previous = token
        return raw.decode("utf-8", errors="replace")


def variants(weights):
    return {"FP32": np.matmul, "W8A8 row": grouped(weights),
            "W8A8 down32": grouped(weights, {"down": 32})}


def compare(weights, tokenizer, prompt="", steps=128):
    prefix = tokenizer.encode(prompt)
    count = len(prefix) - 1 + steps
    if steps < 1 or count > 512:
        raise ValueError("prompt and continuation exceed the 512-position context")
    texts = {}
    for name, linear in variants(weights).items():
        tokens = prefix.copy()
        for pos, logits in enumerate(infer(weights, count, linear, prefix=prefix)):
            if pos + 1 < len(prefix):
                continue
            token = int(logits.argmax())
            if token in (tokenizer.BOS, tokenizer.EOS):
                break
            tokens.append(token)
        texts[name] = tokenizer.decode(tokens)
    return texts


def columns(texts, width):
    if width < 12:
        raise ValueError("column width must be at least 12")
    cols = []
    for name, text in texts.items():
        lines = [name, "-" * width]
        for line in text.split("\n"):
            lines.extend(textwrap.wrap(line, width) or [""])
        cols.append(lines)
    return "\n".join(" | ".join(f"{v:<{width}}" for v in row).rstrip()
                     for row in zip_longest(*cols, fillvalue=""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("tokenizer", type=Path)
    parser.add_argument("--prompt", default="")
    parser.add_argument("--steps", type=int, default=128)
    parser.add_argument("--width", type=int, default=36)
    args = parser.parse_args()
    print(columns(compare(load(args.checkpoint), Tokenizer(args.tokenizer),
                          args.prompt, args.steps), args.width))

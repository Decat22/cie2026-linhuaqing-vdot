"""Independent integer model for the fixed Tiny-LLM benchmark (stdlib only)."""
from math import isqrt
from pathlib import Path


def weights():
    state = 0x20261219

    def byte():
        nonlocal state
        state = (state * 1664525 + 1013904223) & 0xffffffff
        return state >> 24

    def matrix(rows, cols, shift=1):
        return [[((byte() ^ 128) - 128) >> shift for _ in range(cols)] for _ in range(rows)]

    w = dict(tok_emb=matrix(32, 64), pos_emb=matrix(8, 64, 2))
    for _ in range(2):
        scales = [64 + (byte() >> 3) for _ in range(128)]
        w.setdefault("rms_att_w", []).append(scales[::2])
        w.setdefault("rms_ffn_w", []).append(scales[1::2])
        for name in ("q", "k", "v", "o", "gate", "up", "down"):
            rows = 128 if name in ("gate", "up") else 64
            cols = 128 if name == "down" else 64
            w.setdefault("w_" + name, []).append(matrix(rows, cols))
    w["rms_final_w"] = [64 + (byte() >> 3) for _ in range(64)]
    w["w_cls"] = matrix(32, 64)
    return w


def dot(a, b):
    assert len(a) == len(b)
    return sum(x*y for x, y in zip(a, b))


def div(a, b):
    return a // b if a >= 0 else -((-a) // b)


def clip(x, bound=128):
    return min(bound-1, max(-bound, x))


def norm(x, scales):
    rms = isqrt(dot(x, x) // 64 + 1)
    return [clip(div(i*s, rms)) for i, s in zip(x, scales)]


def generate(w, token=5):
    history = [[], []]
    for step in range(4):
        x = [a+b for a, b in zip(w["tok_emb"][token], w["pos_emb"][step])]
        for layer in range(2):
            def project(name, vec):
                return [dot(row, vec) >> 7 for row in w["w_"+name][layer]]

            xn = norm(x, w["rms_att_w"][layer])
            q, k, v = ([clip(a) for a in project(n, xn)] for n in "qkv")
            history[layer].append((k, v))
            ctx = []
            for start in range(0, 64, 16):
                head = slice(start, start+16)
                scores = [dot(q[head], key[head]) >> 5 for key, _ in history[layer]]
                factors = [max(1, 32+s-max(scores))**2 for s in scores]
                for values in zip(*(val[head] for _, val in history[layer])):
                    ctx.append(clip(div(dot(factors, values), sum(factors))))
            x = [clip(a+b, 32768) for a, b in zip(x, project("o", ctx))]
            xn = norm(x, w["rms_ffn_w"][layer])
            hidden = [clip((max(0, a)*b) >> 6)
                      for a, b in zip(project("gate", xn), project("up", xn))]
            x = [clip(a+b, 32768) for a, b in zip(x, project("down", hidden))]
        xn = norm(x, w["rms_final_w"])
        logits = [dot(row, xn) for row in w["w_cls"]]
        token = max(range(32), key=logits.__getitem__)
        yield token, logits


def initializer(array):
    if isinstance(array, int):
        return str(array)
    return "{" + ",".join(map(initializer, array)) + "}"


def emit(path):
    w = weights()
    tokens, logits = zip(*generate(w))
    with path.open("w") as f:
        for name, data in w.items():
            dims = ""
            part = data
            while isinstance(part, list):
                dims += f"[{len(part)}]"
                part = part[0]
            print(f"static int8_t {name}{dims} __attribute__((aligned(16))) = {initializer(data)};", file=f)
        print("static const int golden_tokens[GEN_STEPS] =", initializer(tokens) + ";", file=f)
        print("static const int32_t golden_logits[GEN_STEPS][VOCAB_SIZE] =", initializer(logits) + ";", file=f)
    print("Greedy tokens", *tokens)


def emit_prompts(path):
    w = weights()
    tokens, logits = [], []
    for prompt in range(len(w["tok_emb"])):
        steps, scores = zip(*generate(w, prompt))
        tokens.append(steps)
        logits.append(scores)
    with path.open("w") as f:
        print("static const int expected_tokens[VOCAB_SIZE][GEN_STEPS] =",
              initializer(tokens) + ";", file=f)
        print("static const int32_t expected_logits[VOCAB_SIZE][GEN_STEPS][VOCAB_SIZE] =",
              initializer(logits) + ";", file=f)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--prompts", action="store_true")
    args = parser.parse_args()
    (emit_prompts if args.prompts else emit)(args.output)

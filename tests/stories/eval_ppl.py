"""Teacher-forced next-token metrics on the same text and contexts for all models."""
import argparse
import math
from pathlib import Path
import sys

import numpy as np

from reference import infer, load
from tokenizer import Tokenizer, variants


def log_softmax(logits):
    shifted = logits - logits.max(axis=1, keepdims=True)
    return shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))


def _totals(reference, logits, targets):
    ref = np.asarray(reference, dtype=np.float64)
    pred = np.asarray(logits, dtype=np.float64)
    target = np.asarray(targets)
    if (pred.ndim != 2 or min(pred.shape) == 0 or ref.shape != pred.shape
            or target.shape != (len(pred),) or target.dtype.kind not in "iu"
            or np.any(target < 0) or np.any(target >= pred.shape[1])
            or not np.isfinite(pred).all() or not np.isfinite(ref).all()):
        raise ValueError("invalid logits or next-token targets")
    log_p, log_q = log_softmax(ref), log_softmax(pred)
    best = np.argsort(-pred, axis=1, kind="stable")[:, :5]
    return np.array([
        -log_q[np.arange(len(target)), target].sum(),
        (np.exp(log_p) * (log_p - log_q)).sum(),
        np.count_nonzero(best[:, 0] == target),
        np.any(best == target[:, None], axis=1).sum(),
        np.count_nonzero(best[:, 0] == ref.argmax(axis=1)),
        np.square(pred - ref).sum() / pred.shape[1],
    ])


def _metrics(total, count):
    nll, kl, top1, top5, agreement, mse = total / count
    return dict(nll=float(nll), ppl=math.exp(nll) if nll <= math.log(sys.float_info.max) else math.inf,
                kl=max(0., float(kl)), top1=float(top1), top5=float(top5),
                agreement=float(agreement), rmse=math.sqrt(mse))


def metrics(reference, logits, targets):
    return _metrics(_totals(reference, logits, targets), len(targets))


def evaluate(weights, ids, context=512):
    """Score every transition once. At each window boundary reset the KV cache."""
    if not 1 <= context <= 512 or len(ids) < 2:
        raise ValueError("expected at least one next token and a context in 1..512")
    models = variants(weights)
    totals = {name: np.zeros(6, dtype=np.float64) for name in models}
    for start in range(0, len(ids)-1, context):
        stop = min(start + context, len(ids) - 1)
        prefix, targets = ids[start:stop], ids[start+1:stop+1]
        for name, linear in models.items():
            logits = np.stack(list(infer(weights, len(prefix), linear, inputs=prefix)))
            if name == "FP32":
                ref = logits
            totals[name] += _totals(ref, logits, targets)
    return {name: _metrics(total, len(ids)-1) for name, total in totals.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("tokenizer", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--text", help="UTF-8 text to score")
    source.add_argument("--text-file", "--file", type=Path, help="UTF-8 corpus")
    parser.add_argument("--context", type=int, default=512)
    parser.add_argument("--eos", action="store_true", help="also score the end-of-sequence token")
    args = parser.parse_args(argv)
    text = args.text if args.text is not None else args.text_file.read_text(encoding="utf-8")
    ids = Tokenizer(args.tokenizer).encode(text, eos=args.eos)
    results = evaluate(load(args.checkpoint), ids, args.context)
    print(f"Teacher forcing   targets={len(ids)-1}   context={args.context}   EOS={args.eos}")
    print("Model             NLL       PPL    KL(FP32||Q)   Top-1    Top-5  FP32 match    RMSE")
    for name, x in results.items():
        print(f"{name:12s} {x['nll']:9.6f} {x['ppl']:9.4f} {x['kl']:13.7f} "
              f"{x['top1']:8.2%} {x['top5']:8.2%} {x['agreement']:11.2%} {x['rmse']:8.5f}")


if __name__ == "__main__":
    main()

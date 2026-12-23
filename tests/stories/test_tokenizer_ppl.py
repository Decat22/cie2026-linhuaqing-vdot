import math
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from eval_ppl import evaluate, metrics
from reference import SHAPES, infer
from tokenizer import Tokenizer, columns, compare, variants


def vocabulary():
    pieces = ["<unk>", "<s>", "</s>"] + [f"<0x{i:02X}>" for i in range(256)]
    pieces += [" ", "a", "b", "c", "ab", "bc", " ab", "abc"]
    pieces += [f"piece{i}" for i in range(512-len(pieces))]
    scores = {"ab": 4., "bc": 3., " ab": 5., "abc": 1.}
    return struct.pack("<I", 12) + b"".join(
        struct.pack("<fI", scores.get(piece, 0.), len(piece)) + piece.encode()
        for piece in pieces)


class TokenizerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tok512.bin"
        self.path.write_bytes(vocabulary())
        self.tokenizer = Tokenizer(self.path)

    def test_ranked_merges_and_byte_fallback(self):
        t = self.tokenizer
        self.assertEqual(t.encode("abc"), [1, t.index[" ab"], t.index["c"]])
        self.assertEqual(t.encode("", bos=False, eos=True), [2])
        for text in ("", " abc", "abc ab abc", "故事 🌎\nabc"):
            self.assertEqual(t.decode(t.encode(text, eos=True) + [t.index["b"]]), text)
        for bad in (-1, 512):
            with self.assertRaises(ValueError):
                t.decode([bad])

    def test_bad_records(self):
        raw = vocabulary()
        for bad in (raw[:2], raw[:-1], raw + b"x", raw.replace(b"<0xAB>", b"<0xZZ>"),
                    raw[:4] + struct.pack("<f", math.nan) + raw[8:]):
            self.path.write_bytes(bad)
            with self.assertRaises(ValueError):
                Tokenizer(self.path)

    def test_generation_and_windowed_teacher_forcing(self):
        rng = np.random.default_rng(42)
        w = {key: rng.standard_normal(shape, dtype=np.float32)*.1
             for key, shape in SHAPES.items()}
        t = self.tokenizer
        texts = compare(w, t, "abc", 3)
        self.assertEqual(list(texts), ["FP32", "W8A8 row", "W8A8 down32"])
        self.assertTrue(all(text.startswith("abc") for text in texts.values()))
        self.assertEqual(columns(texts, 20).splitlines()[0].count("|"), 2)
        with self.assertRaises(ValueError):
            compare(w, t, "abc", 512)
        ids = t.encode("abc abc", eos=True)
        got = evaluate(w, ids, context=2)
        for name, model in variants(w).items():
            # Count every boundary transition, including the short last window.
            predictions = []
            for i in range(len(ids) - 1):
                ctx = ids[i-i%2:i+1]
                predictions.append(list(infer(w, len(ctx), model, inputs=ctx))[-1])
            if name == "FP32":
                ref = predictions
            expected = metrics(ref, predictions, ids[1:])
            for key, value in expected.items():
                self.assertAlmostEqual(got[name][key], value, places=10)


class MetricTests(unittest.TestCase):
    def test_known_distribution(self):
        logits = np.full((2, 6), 1000.)
        values = metrics(logits, logits, [0, 5])
        self.assertAlmostEqual(values["nll"], math.log(6))
        self.assertAlmostEqual(values["ppl"], 6)
        self.assertEqual((values["top1"], values["top5"]), (.5, .5))
        self.assertEqual((values["kl"], values["rmse"], values["agreement"]), (0, 0, 1))
        pred = np.log([[.25, .75]])
        values = metrics([[0, 0]], pred, [1])
        self.assertAlmostEqual(values["kl"], .5 * math.log(4/3))
        self.assertAlmostEqual(values["rmse"], float(np.sqrt(np.mean(pred**2))))
        self.assertEqual((values["agreement"], values["top1"]), (0, 1))

    def test_invalid_inputs(self):
        for logits, target in (([[0, math.nan]], [1]), ([[1]], [0]), ([[1, 2]], [-1]),
                               ([[1, 2]], [2]), ([[1, 2]], [1.5]), ([[1, 2]], [])):
            with self.assertRaises(ValueError):
                metrics([[1, 2]], logits, target)
        for ids, context in (([1], 8), ([1, 2], 0), ([1, 2], 513)):
            with self.assertRaises(ValueError):
                evaluate({}, ids, context)

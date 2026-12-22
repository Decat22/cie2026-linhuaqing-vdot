import unittest

import numpy as np

from ablate import grouped
from reference import SHAPES, w8a8


class GroupTests(unittest.TestCase):
    def test_float_bypass_and_padding(self):
        rng = np.random.default_rng(101)
        weights = {k: rng.standard_normal(s, dtype=np.float32) for k, s in SHAPES.items()}
        default = grouped(weights)
        split = grouped(weights, {"down": 32})
        bypass = grouped(weights, bypass="down")
        for w in [weights["down"][4], weights["embedding"], weights["q"][0]]:
            x = rng.standard_normal(w.shape[1], dtype=np.float32)
            ref = w8a8(w, x)
            np.testing.assert_array_equal(default(w, x), ref)
            if len(x) == 172:
                expected = sum(w8a8(w[:, i:i+32], x[i:i+32]) for i in range(0, 172, 32))
                np.testing.assert_allclose(split(w, x), expected, atol=1e-5)
                np.testing.assert_array_equal(bypass(w, x), w @ x)
            else:
                np.testing.assert_array_equal(split(w, x), ref)
                np.testing.assert_array_equal(bypass(w, x), ref)

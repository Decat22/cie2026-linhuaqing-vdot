import unittest

import numpy as np

from export_step import panels
from reference import quantize, w8a8


class Panels(unittest.TestCase):
    def test_replay(self):
        rng = np.random.default_rng(20261222)
        for m, k in ((64, 64), (32, 64), (172, 64), (64, 172), (512, 64)):
            matrix = rng.standard_normal((m, k), dtype=np.float32)
            x = rng.standard_normal(k, dtype=np.float32)
            matrix[0] = 0
            rows, cols, packed, px, expected, result = panels(matrix, x)
            self.assertEqual(rows % 8, 0)
            self.assertEqual(cols % 64, 0)
            actual = np.zeros(rows, dtype=np.int64)
            for start in range(0, cols, 128):
                panel = packed[start*rows:(start+128)*rows].reshape(rows, -1)
                actual += panel.astype(np.int64) @ px[start:start+128]
            np.testing.assert_array_equal(actual, expected)
            np.testing.assert_array_equal(expected[m:], 0)
            np.testing.assert_array_equal(px[k:], 0)
            np.testing.assert_array_equal(result, w8a8(matrix, x))

    def test_ties_and_zero(self):
        q, scale = quantize(np.array([[0, 0, 0], [-127, .5, 1.5]], dtype=np.float32))
        np.testing.assert_array_equal(q, [[0, 0, 0], [-127, 0, 2]])
        np.testing.assert_array_equal(scale, [1, 1])

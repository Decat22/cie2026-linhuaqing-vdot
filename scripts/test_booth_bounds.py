"""Arithmetic reference for a candidate signed radix-4 dot product."""
import unittest


def signed(value, width):
    sign = 1 << (width - 1)
    return (value + sign) % (2 * sign) - sign


def product(a, b):
    """Sign-extend each conditional complement before adding its correction."""
    rows = correction = 0
    for shift in range(0, 8, 2):
        bits = ((b << 1) >> shift) & 7
        digit = (bits & 1) + ((bits >> 1) & 1) - 2 * (bits >> 2)
        x = abs(digit) * a
        row = signed(~x if digit < 0 else x, 9)
        rows += row << shift
        correction += int(digit < 0) << shift
    return rows + correction


class BoothBounds(unittest.TestCase):
    def test_all_signed_bytes(self):
        for a in range(-128, 128):
            for b in range(-128, 128):
                self.assertEqual(product(a, b), a * b, (a, b))

    def test_narrow_negation_loses_positive_endpoint(self):
        self.assertEqual(signed(-2 * -128, 9), -256)
        self.assertEqual(product(-128, -2), 256)

    def test_sixteen_lane_bounds(self):
        low, high = 16 * product(-128, 127), 16 * product(-128, -128)
        self.assertEqual((low, high), (-260096, 262144))
        self.assertNotEqual(signed(high, 19), high)
        for dot in (low, high):
            self.assertEqual(signed(dot, 20), dot)
            for old in (-2**31, 2**31 - 1):
                exact = dot + old
                self.assertEqual(signed(exact, 33), exact)
                # A 32-bit accumulator may wrap after each lane.
                acc = old
                for _ in range(16):
                    acc = signed(acc + dot // 16, 32)
                self.assertEqual(acc, signed(exact, 32))

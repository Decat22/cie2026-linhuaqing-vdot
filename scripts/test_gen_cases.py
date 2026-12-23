from io import StringIO
import unittest

import gen_cases


class RandomCasesTests(unittest.TestCase):
    def test_four_oracles_and_boundaries(self):
        seed = 20261127
        cases = list(gen_cases.make_cases(256, seed))
        self.assertEqual(len(cases), 256)
        self.assertEqual(cases, list(gen_cases.make_cases(256, seed)))
        self.assertNotEqual(cases[0], next(gen_cases.make_cases(1, seed + 1)))
        for a, b, acc, expected in cases:
            self.assertEqual((len(a), len(b)), (16, 16))
            self.assertTrue(all(-128 <= v <= 127 for v in a + b))
            self.assertTrue(all(a[8:] + b[8:]))
            products = [x*y for x, y in zip(a, b)]
            reference = tuple((sum(products[:n]) + add) % 2**32
                              for n in (8, 16) for add in (0, acc))
            self.assertEqual(expected, reference)
        for bound in (0x7fffffff, 0xffffffff):
            for index in (0, 2):
                self.assertTrue(any(acc == bound and 0 < e[index] < 2**31
                                    for _, _, acc, e in cases))

    def test_header_and_signed_bytes(self):
        header = StringIO()
        gen_cases.emit(header, 3, 99)
        self.assertIn("#define RANDOM_CASE_COUNT 3", header.getvalue())
        self.assertIn("random_expected[RANDOM_CASE_COUNT][4]", header.getvalue())
        self.assertEqual(gen_cases.model([128, 255] * 4, [1, 2] * 4), -520)
        with self.assertRaises(ValueError):
            gen_cases.emit(header, 0, 1)

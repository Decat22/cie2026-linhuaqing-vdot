"""Validate the standalone model inputs against the original C initializer."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from oracle import generate, weights

HERE = Path(__file__).resolve().parent


class OracleTests(unittest.TestCase):
    def test_integer_quotients(self):
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / "quotients"
            subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                            HERE / "test_fixed_point.c", "-o", program], check=True)
            result = subprocess.check_output([program], text=True)
        self.assertEqual(result.strip(), "QUOTIENT_PASS cases=11728306")

    def test_initializer(self):
        arrays = weights()
        lines = ['#include <stdio.h>', '#include "model_weights.h"',
                 'int main(void) {', 'init_model_weights();']
        for name in arrays:
            lines.append(f'fwrite({name}, 1, sizeof({name}), stdout);')
        lines.append("return 0; }")

        def flatten(a):
            if isinstance(a, int):
                yield a & 255
            else:
                for part in a:
                    yield from flatten(part)

        expected = bytes(v for array in arrays.values() for v in flatten(array))
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / "init"
            subprocess.run(["cc", "-std=c11", "-I", str(HERE), "-x", "c", "-",
                            "-o", program], input="\n".join(lines), text=True, check=True)
            actual = subprocess.check_output([program])
        self.assertEqual(len(actual), len(expected))
        for idx, (a, b) in enumerate(zip(actual, expected)):
            if a != b:
                self.fail(f"initializer mismatch at byte {idx}: {a} vs {b}")

    def test_generation(self):
        trace = list(generate(weights()))
        self.assertEqual([tok for tok, _ in trace], [14, 31, 6, 29])
        self.assertEqual([len(logits) for _, logits in trace], [32]*4)


if __name__ == "__main__":
    unittest.main()

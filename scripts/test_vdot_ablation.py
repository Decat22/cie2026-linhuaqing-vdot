import unittest
from pathlib import Path

from gen_vdot_ablation import generate_module


class AblationTests(unittest.TestCase):
    def test_generated_rtl(self):
        synthesis = Path(__file__).resolve().parents[1] / "docs/synthesis"
        for name, terms, cut, start, split, bus in (
            ("vdot_acc_csa_pipe2_opt", 8, 4, 3, 19, 63),
            ("vdot16_acc_csa_pipe2_cut6", 16, 6, 4, 20, 91),
            ("vdot16_acc_csa_pipe2", 16, 4, 4, 20, 64),
        ):
            with self.subTest(module=name):
                source, stats = generate_module(
                    terms, cut, split, name, cpa_start=start, unified_16=terms == 16
                )
                self.assertEqual(stats["s1_bus_w"], bus)
                self.assertEqual(stats["ffs"], 1 + bus + 32 - split + 32)
                self.assertEqual(stats["cpa_width"], 16)
                self.assertEqual(source, (synthesis / f"{name}.v").read_text())
                self.assertEqual(source.count("if (!rst_n)"), 1)
                self.assertIn("if (!rst_n) s1_is_vdot <= 1'b0;", source)

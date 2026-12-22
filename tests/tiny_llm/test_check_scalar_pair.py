import tempfile
import unittest
from pathlib import Path

from check_scalar_pair import check_pair


class ScalarPairTests(unittest.TestCase):
    def make_run(self, root, tile, image, difftest=True):
        root.mkdir()
        (root / "build-config.txt").write_text(f"SCALAR_TILE={tile}\n")
        (root / "scalar.bin").write_bytes(image)
        (root / "scalar.log").write_text(
            ("Difftest enabled.\n" if difftest else "") +
            "MODEL_BEGIN 0\nTOKENS 14 31 6 29\n"
            "MODEL_PASS 0 523 417\nHIT GOOD TRAP\n")
        (root / "scalar.exit").write_text("0\n")

    def test_distinct_valid_pair(self):
        with tempfile.TemporaryDirectory() as td:
            base, cand = Path(td) / "base", Path(td) / "candidate"
            self.make_run(base, 0, b"baseline")
            self.make_run(cand, 4, b"candidate")
            self.assertEqual(check_pair(base, cand)[2:], ((523, 417), (523, 417)))

    def test_legacy_config_matches_explicit_defaults(self):
        with tempfile.TemporaryDirectory() as td:
            base, cand = Path(td) / "base", Path(td) / "candidate"
            self.make_run(base, 0, b"baseline")
            self.make_run(cand, 4, b"candidate")
            cfg = cand / "build-config.txt"
            cfg.write_text("SCALAR_TILE=4\nRMS_SUM_PAIR=0\nRVV_QK=0\n")
            self.assertEqual(check_pair(base, cand)[2:], ((523, 417), (523, 417)))

    def test_mixed_or_ambiguous_flags_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base, cand = Path(td) / "base", Path(td) / "candidate"
            self.make_run(base, 0, b"baseline")
            self.make_run(cand, 4, b"candidate")
            for extra in ("RMS_SUM_PAIR=1", "RVV_QK=1", "RVV_QK=2",
                          "SCALAR_TILE=4", "UNKNOWN=1"):
                with self.subTest(extra=extra):
                    (cand / "build-config.txt").write_text(f"SCALAR_TILE=4\n{extra}\n")
                    with self.assertRaisesRegex(ValueError, extra.split("=")[0]):
                        check_pair(base, cand)

    def test_identical_images_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            base, cand = Path(td) / "base", Path(td) / "candidate"
            self.make_run(base, 0, b"same")
            self.make_run(cand, 4, b"same")
            with self.assertRaisesRegex(ValueError, "byte-identical"):
                check_pair(base, cand)

    def test_candidate_screen_can_skip_difftest(self):
        with tempfile.TemporaryDirectory() as td:
            base, cand = Path(td) / "base", Path(td) / "candidate"
            self.make_run(base, 0, b"baseline")
            self.make_run(cand, 4, b"candidate", difftest=False)
            self.assertEqual(check_pair(base, cand, candidate_no_diff=True)[2:],
                             ((523, 417), (523, 417)))
            with self.assertRaisesRegex(ValueError, "DiffTest"):
                check_pair(base, cand)


if __name__ == "__main__":
    unittest.main()

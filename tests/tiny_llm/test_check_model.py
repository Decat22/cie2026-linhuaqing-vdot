import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from check_model import report, validate


class ModelLogTests(unittest.TestCase):
    tokens = "14 31 6 29"
    good = ("Difftest enabled.\nMODEL_BEGIN 3\r\nTOKENS 14 31 6 29\r\n"
            "MODEL_PASS 3 523 417\r\nHIT GOOD TRAP\n")

    def test_rtl(self):
        self.assertEqual(validate(self.good, "0", 3, self.tokens), (523, 417))
        for bad in (self.good * 2, self.good + "ABORT", self.good + "LOGIT_FAIL",
                    self.good.replace("TRAP", "TRAP at pc = 0x000e"),
                    self.good.replace("523", "0"), self.good.replace("29", "28"),
                    self.good.replace("BEGIN 3", "BEGIN 2"), self.good.replace("PASS 3", "PASS 0"),
                    self.good.replace("HIT GOOD TRAP", ""), self.good + "TOKENS 14 31 6 29"):
            with self.assertRaises(ValueError):
                validate(bad, "0", 3, self.tokens)
        with self.assertRaises(ValueError):
            validate(self.good, "1", 3, self.tokens)

    def test_standalone(self):
        text = self.good.replace("Difftest enabled.", "")
        with self.assertRaises(ValueError):
            validate(text, "0", 3, self.tokens)
        self.assertEqual(validate(text, "0", 3, self.tokens, rtl=False), (523, 417))

    def test_rtl_screening_without_difftest(self):
        text = self.good.replace("Difftest enabled.\n", "")
        self.assertEqual(validate(text, "0", 3, self.tokens,
                                 require_diff=False), (523, 417))
        with self.assertRaisesRegex(ValueError, "DiffTest"):
            validate(text, "0", 3, self.tokens)

    def test_report_accepts_selected_backend_subset(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scalar.log").write_text(self.good.replace("BEGIN 3", "BEGIN 0").replace("PASS 3", "PASS 0"))
            (root / "scalar.exit").write_text("0\n")
            report(root, backends=("scalar",))
            with self.assertRaises(ValueError):
                report(root, backends=())
            with self.assertRaises(ValueError):
                report(root, backends=("scalar", "scalar"))


if __name__ == "__main__":
    unittest.main()

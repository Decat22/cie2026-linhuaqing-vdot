import unittest

from bench_emu import progress


class PrefixTimingTests(unittest.TestCase):
    log = ("Difftest enabled.\nMODEL_BEGIN 0\n"
           "Core-0 instrCnt = 35,001, cycleCnt = 22,000, IPC = 1.591\n")

    def test_matching_prefix(self):
        self.assertEqual(progress(self.log, 22000), ("0", 35001))

    def test_reject_incomparable_runs(self):
        for bad in (self.log.replace("MODEL_BEGIN", "BOOT"),
                    self.log.replace("Difftest enabled", "disabled"),
                    self.log.replace("22,000", "21,999"),
                    self.log + "HIT GOOD TRAP", self.log + "LOGIT_FAIL",
                    self.log + "different at pc", self.log * 2):
            with self.assertRaises(ValueError):
                progress(bad, 22000)

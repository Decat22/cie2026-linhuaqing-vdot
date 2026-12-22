import unittest
from unittest.mock import patch

from bench_emu import memory_env, progress


class PrefixTimingTests(unittest.TestCase):
    @patch.dict("os.environ", {"GLIBC_TUNABLES": "glibc.malloc.hugetlb=2:glibc.malloc.trim_threshold=5000"})
    def test_memory_control(self):
        for label, mode in (("A", 0), ("B", 1)):
            self.assertEqual(memory_env(label)["GLIBC_TUNABLES"],
                             f"glibc.malloc.trim_threshold=5000:glibc.malloc.hugetlb={mode}")

    log = ("Difftest enabled.\nMODEL_BEGIN 0\n"
           "Core 0: EXCEEDING CYCLE/INSTR LIMIT at pc = 0x80000000\n"
           "Core-0 instrCnt = 35,001, cycleCnt = 22,000, IPC = 1.591\n")

    def test_matching_prefix(self):
        self.assertEqual(progress(self.log, 22000), ("0", 35001))
        plain = self.log.replace("35,001", "37535").replace("22,000", "22000")
        self.assertEqual(progress(plain, 22000), ("0", 37535))

    def test_reject_incomparable_runs(self):
        for bad in (self.log.replace("MODEL_BEGIN", "BOOT"),
                    self.log.replace("EXCEEDING", "MISSING"),
                    self.log.replace("35,001", "3,5001"),
                    self.log.replace("Difftest enabled", "disabled"),
                    self.log.replace("22,000", "21,999"),
                    self.log + "HIT GOOD TRAP", self.log + "LOGIT_FAIL",
                    self.log + "different at pc", self.log * 2):
            with self.assertRaises(ValueError):
                progress(bad, 22000)

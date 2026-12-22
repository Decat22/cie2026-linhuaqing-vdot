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
        self.assertEqual(progress(self.log, 22000), ("0", 35001, 0x80000000))
        plain = self.log.replace("35,001", "37535").replace("22,000", "22000")
        self.assertEqual(progress(plain, 22000), ("0", 37535, 0x80000000))

    def test_diff_and_stop_pc(self):
        off = self.log.replace("Difftest enabled.", "")
        self.assertEqual(progress(self.log, 22000), progress(off, 22000, diff=False))
        with self.assertRaises(ValueError):
            progress(self.log, 22000, diff=False)
        other = self.log.replace("0x80000000", "0x80001a36")
        self.assertNotEqual(progress(self.log, 22000), progress(other, 22000))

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


class FullTimingTests(unittest.TestCase):
    def test_panel_logs(self):
        from bench_emu import completed
        from pathlib import Path
        root = Path(__file__).resolve().parents[1] / "results/model/panel"
        log = (root / "vdotacc.log").read_text()
        self.assertEqual(completed(log, "vdotacc"),
                         ("3", 104154, 0x800023d6, 152452, 136772, 99901))
        for bad in (log.replace("14 31", "14 30"), log.replace("104,154", "99,900"),
                    log.replace("152,452", "136,771"), log.replace("Difftest enabled", ""),
                    log.replace("HIT GOOD TRAP", "HIT BAD TRAP"),
                    log + "EXCEEDING CYCLE/INSTR LIMIT"):
            with self.assertRaises(ValueError):
                completed(bad, "vdotacc")
        with self.assertRaises(ValueError):
            completed(log, "rvv")

    def test_full_abba(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import MagicMock
        from bench_emu import main

        data = (Path(__file__).resolve().parents[1] / "results/model/panel/rvv.log").read_bytes()
        calls = []

        def replay(cmd, stdout, **kwargs):
            calls.append(Path(cmd[0]).name)
            self.assertNotIn("-C", cmd)
            self.assertTrue(cmd[-1].startswith("--diff="))
            stdout.write(data)
            proc = MagicMock()
            proc.__enter__.return_value.wait.return_value = 0
            return proc

        with TemporaryDirectory() as tmp:
            argv = ["bench", "one", "two", "image", "ref", tmp + "/logs", "--full", "rvv"]
            out = StringIO()
            with patch("sys.argv", argv), patch("bench_emu.subprocess.Popen", replay), \
                    redirect_stdout(out):
                main()
            self.assertEqual(calls, ["one", "two", "two", "one"])
            self.assertIn("full speedup=", out.getvalue())
            self.assertEqual(out.getvalue().count("model_cycles=226409"), 4)

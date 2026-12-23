"""Regression tests for log truncation, duplicate samples and bad traps."""
from pathlib import Path
import unittest

from check_finals import check
from summarize_gemv import summary

RESULTS = Path(__file__).resolve().parents[1] / "tests/results"


class VerdictTests(unittest.TestCase):
    def test_six_tiers(self):
        for path in (RESULTS / "gemv_v16").glob("*.log"):
            check("gemv", path.read_text())
        text = (RESULTS / "gemv_v16/prefetch.log").read_text()
        self.assertIn("SPEEDUP_VDOT16ACC_VS_RVV_WIDE=4.2175x", summary(text))
        for line in text.splitlines():
            if not line.startswith(("SAMPLE_", "GEMV_MISMATCH_")):
                continue
            bad_value = line.partition("=")[0] + ("=1" if "MISMATCH" in line else "=0")
            for bad in ("", line + "\n" + line, bad_value, line + "bad"):
                with self.subTest(line=line, bad=bad), self.assertRaises(ValueError):
                    check("gemv", text.replace(line, bad))

    def test_gemv_cannot_silently_drop_to_four_tiers(self):
        old = (RESULTS / "gemv_direct/gemv_run.log").read_text()
        for prefix in ("6-Tier", "GEMV_MISMATCH_RVV_WIDE=0", "SAMPLE_0_GEMV_VDOT16ACC_CYCLES=123"):
            with self.assertRaises(ValueError):
                check("gemv", prefix + "\n" + old)
        with self.assertRaises(ValueError):
            summary(old)

    def test_completed_runs(self):
        for name in ("gemv", "benchmark"):
            check(name, (RESULTS / f"gemv_sweep/{name}_run.log").read_text())
        check("tails", (RESULTS / "gemv_direct/tails_run.log").read_text())
        check("exceptions_and_spec", (RESULTS / "FINALS_EXCEPTIONS_AND_SPEC.log").read_text())

    def test_incomplete_benchmark(self):
        text = (RESULTS / "gemv_sweep/benchmark_run.log").read_text()
        for bad in (text.split("SAMPLE_4_BASELINE_COMPUTE_INSTRET")[0],
                    text.replace("SAMPLE_4_", "SAMPLE_3_"),
                    text.replace("SAMPLE_1_BASELINE_E2E_CYCLES=2545", "SAMPLE_1_BASELINE_E2E_CYCLES=0"),
                    text.replace("HIT GOOD TRAP", "")):
            with self.assertRaises(ValueError):
                check("benchmark", bad)

    def test_guest_failures_override_good_trap(self):
        text = (RESULTS / "gemv_sweep/gemv_run.log").read_text()
        for bad in (text + "HIT BAD TRAP", text + "ABORT at pc", text + "different at pc",
                    text.replace("GEMV_MISMATCH_VDOTACC=0", "GEMV_MISMATCH_VDOTACC=1"),
                    text.replace("GEMV_ALL_PASS", "")):
            with self.assertRaises(ValueError):
                check("gemv", bad)

    def test_projection_schedules(self):
        for name in ("wide", "tree"):
            tag = name.upper()
            text = "".join(f"{tag} {k} {i} 35 25\n" for k in (64, 128) for i in range(1, 9))
            text += f"{tag}_PASS\nHIT GOOD TRAP"
            check(name, text)
            for bad in (text.replace("128 2", "128 1"), text.replace("35 25", "35 0"),
                        text.replace("128 8 35 25", ""), text.replace("64 1", "16 1"), text.replace(tag + "_PASS", "")):
                with self.assertRaises(ValueError):
                    check(name, bad)

    def test_reuse(self):
        text = (RESULTS / "model/reuse_run.log").read_text()
        check("reuse", text)
        for bad in (text.replace("REUSE 0 ", "REUSE 1 "), text.replace("REUSE_PASS", ""),
                    text.replace("REUSE 5 2193", "REUSE 5 0")):
            with self.assertRaises(ValueError):
                check("reuse", bad)

    def test_scale(self):
        text = "SCALE 32 20\nSCALE_PASS\nHIT GOOD TRAP"
        check("scale", text)
        for bad in (text.replace("32", "0"), text + "\nSCALE 32 20", text.replace("SCALE_PASS", "")):
            with self.assertRaises(ValueError):
                check("scale", bad)

    def test_mix(self):
        text = "".join(f"MIX {i} 30 20\n" for i in range(1, 9)) + "MIX_PASS\nHIT GOOD TRAP"
        check("mix", text)
        for bad in (text.replace("MIX 2", "MIX 3"), text.replace("30 20", "0 20"),
                    text.replace("MIX_PASS", "")):
            with self.assertRaises(ValueError):
                check("mix", bad)

    def test_post(self):
        text = (RESULTS / "model/post_run.log").read_text()
        check("post", text)
        for bad in (text.replace("POST 2 ", "POST 1 "), text.replace("POST 0 ", "POST 0 0 "),
                    text.replace("POST_PASS", "")):
            with self.assertRaises(ValueError):
                check("post", bad)

    def test_score_prefixes(self):
        text = "".join(f"QK {i} 30 20\n" for i in range(1, 9)) + "SCORES_PASS\nHIT GOOD TRAP"
        check("scores", text)
        for bad in (text.replace("QK 7", "QK 8"), text.replace("30 20", "30 0"),
                    text.replace("SCORES_PASS", "")):
            with self.assertRaises(ValueError):
                check("scores", bad)

    def test_missing_projection(self):
        with self.assertRaises(ValueError):
            check("projection", "PROJ 32 64 803 641\nPROJ_PASS\nHIT GOOD TRAP")


if __name__ == "__main__":
    unittest.main()

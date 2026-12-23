"""Regression tests for log truncation, duplicate samples and bad traps."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from check_finals import check, check_exception_counts, main
import parse_latency
from summarize_gemv import summary
from summarize_random import summary as random_summary

RESULTS = Path(__file__).resolve().parents[1] / "tests/results"


class VerdictTests(unittest.TestCase):
    def test_latency_self_accumulation(self):
        text = (RESULTS / "STEP8A_LATENCY_RUN.log").read_text()
        self.assertEqual(set(parse_latency.samples(text)), {"VADD", "VDOT", "BASELINE"})
        with self.assertRaises(ValueError):
            check("latency", text)
        text += "\n" + "".join(
            f"SAMPLE_{i}_{name}_CHAIN_CYCLES={cycles+i}\n"
            for name, cycles in (("VDOTACC", 144), ("VDOT16ACC", 159)) for i in range(3))
        check("latency", text)
        output = StringIO()
        with patch("sys.argv", ["parse_latency.py", "latency.log"]), \
                patch("builtins.open", return_value=StringIO(text)), redirect_stdout(output):
            self.assertEqual(parse_latency.main(), 0)
        self.assertIn("L_VDOTACC_CYCLES=4.53", output.getvalue())
        self.assertIn("L_VDOT16ACC_CYCLES=5.00", output.getvalue())
        for bad in ("", "SAMPLE_1_VDOT16ACC_CHAIN_CYCLES=0",
                    "SAMPLE_0_VDOT16ACC_CHAIN_CYCLES=160"):
            with self.assertRaises(ValueError):
                check("latency", text.replace("SAMPLE_1_VDOT16ACC_CHAIN_CYCLES=160", bad))

    def test_latency_vdot16_probe(self):
        text = (RESULTS / "STEP8A_LATENCY_RUN.log").read_text()
        text += "\n".join(
            f"SAMPLE_{i}_VDOT16_CHAIN_CYCLES={160 + i}" for i in range(3)
        ) + "\n"
        text += "\n".join(
            f"SAMPLE_{i}_{name}_CHAIN_CYCLES={160 + i}"
            for name in ("VDOTACC", "VDOT16ACC") for i in range(3)
        ) + "\n"
        samples = parse_latency.samples(text)
        self.assertIn("VDOT16", samples)
        output = StringIO()
        with patch("sys.argv", ["parse_latency.py", "latency.log"]), \
                patch("builtins.open", return_value=StringIO(text)), redirect_stdout(output):
            self.assertEqual(parse_latency.main(), 0)
        expected = (161 - sorted(samples["VADD"])[1]) / 32
        self.assertIn(f"L_VDOT16_CYCLES={expected:.2f}", output.getvalue())
        check("latency", text)

    def test_random_verdict_matches_requested_count_and_exit(self):
        text = ("CASE_COUNT=42\nRESULT_MISMATCH_COUNT=0\nUPPER_NOT_CLEARED_COUNT=0\n"
                "RANDOM_ALL_PASS_42_OF_42\nHIT GOOD TRAP\n")
        check("random", text)
        for line in text.splitlines()[:4]:
            for replacement in ("", line+"\n"+line, line+"1"):
                with self.assertRaises(ValueError):
                    check("random", text.replace(line, replacement))
        for count, rc, expected in ((42, 0, 0), (256, 0, 1), (42, 1, 1)):
            with redirect_stdout(StringIO()) as result:
                self.assertEqual(random_summary(text, count, 17, rc), expected)
            self.assertIn("SEED=17", result.getvalue())
            self.assertIn("RANDOM_TEST_VERDICT=" + ("FAIL" if expected else "PASS"), result.getvalue())

    def test_sum_pair(self):
        text = "".join(f"SUM_PAIR {i} 95 80\n" for i in range(8)) + "SUM_PAIR_PASS\nHIT GOOD TRAP"
        check("sum_pair", text)
        for bad in (text.replace("SUM_PAIR 1", "SUM_PAIR 2"), text.replace("95 80", "95 0"),
                    text.replace("SUM_PAIR 7 95 80", ""), text.replace("SUM_PAIR_PASS", "")):
            with self.assertRaises(ValueError):
                check("sum_pair", bad)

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
        old = (RESULTS / "gemv_direct/tails_run.log").read_text()
        with self.assertRaises(ValueError):
            check("tails", old)
        valid = old.replace("dots=198 gemv=88", "dots=330 gemv=176")
        check("tails", valid)
        with self.assertRaises(ValueError):
            check("tails", valid.replace("gemv=176", "gemv=1760"))

    def test_cli_inference_and_explicit_suite(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            logs = []
            for filename, marker in (("counter.log", "PERF_COUNTER_SANITY_PASS"),
                                     ("acc_chain_run.log", "ACC_CHAIN_PASS")):
                path = Path(tmp) / filename
                path.write_text(f"{marker}\nHIT GOOD TRAP\n")
                logs.append(str(path))
            self.assertEqual(main(logs), 0)
            renamed = path.rename(Path(tmp) / "original.log")
            self.assertEqual(main([str(renamed)]), 1)
            self.assertEqual(main(["--suite", "acc_chain", str(renamed)]), 0)
            self.assertEqual(main(["--suite", "counter", str(renamed)]), 1)

    def test_exception_suite_includes_vdot16(self):
        old = (RESULTS / "FINALS_EXCEPTIONS_AND_SPEC.log").read_text()
        check_exception_counts(old, expected=62)
        with self.assertRaises(ValueError):
            check("exceptions_and_spec", old)
        text = old.replace("_CASES=62", "_CASES=124")
        check("exceptions_and_spec", text)
        for key in ("TOTAL_CASES", "PASSED_CASES"):
            line = key + "=124"
            for bad in ("", line + "\n" + line, key + "=123", line + "x"):
                with self.assertRaises(ValueError):
                    check("exceptions_and_spec", text.replace(line, bad))

    def test_accumulator_probe_pairs(self):
        text = "".join(f"{tag} {i} 80 140\n" for i in range(8)
                       for tag in ("ACC_CHAIN", "ACC_CHAIN16"))
        text += "ACC_CHAIN16_PASS\nACC_CHAIN_PASS\nHIT GOOD TRAP\n"
        check("acc_chain", text)
        for bad in ("ACC_CHAIN16_PASS", "ACC_CHAIN16 3 80 140", "ACC_CHAIN 4 80 140"):
            with self.assertRaises(ValueError):
                check("acc_chain", text.replace(bad, ""))

    def test_full_width_compute(self):
        text = (RESULTS / "gemv_sweep/benchmark_run.log").read_text() + "\n"
        expected = {"VDOT16": -61333, "VDOT16ACC": 33 * -61333, "BASELINE16": -61333}
        for kernel, result in expected.items():
            text += f"{kernel}_COMPUTE_RESULT={result}\n"
            for i in range(5):
                for key in ("CYCLES", "INSTRET"):
                    text += f"SAMPLE_{i}_{kernel}_COMPUTE_{key}=281\n"
        check("benchmark", text)
        for line in ("SAMPLE_1_BASELINE16_COMPUTE_CYCLES=281",
                     "SAMPLE_4_VDOT16ACC_COMPUTE_INSTRET=281", "VDOT16_COMPUTE_RESULT=-61333"):
            for replacement in ("", line + "\n" + line, line.split("=")[0] + "=0"):
                with self.assertRaises(ValueError):
                    check("benchmark", text.replace(line, replacement))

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

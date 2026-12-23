"""Exercise the Linux suite list and its reports without AM or a simulator."""
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from check_finals import check
from sim_batch import parse_job, validate
from summarize_probes import summary


ROOT = Path(__file__).resolve().parents[1]
COUNTER = """CYCLE_DELTA_16=120
INSTRET_DELTA_16=30
CYCLE_DELTA_64=90
INSTRET_DELTA_64=100
PERF_COUNTER_SANITY_PASS"""
CHAINS = "".join(f"ACC_CHAIN {i} 80 144\nACC_CHAIN16 {i} 80 176\n" for i in range(8))
CHAINS += "ACC_CHAIN16_PASS\nACC_CHAIN_PASS"
STORIES = """REPLAY_BENCH_RVV_WIDE_CYCLES=300
REPLAY_BENCH_RVV_WIDE_INSTRET=90
REPLAY_BENCH_VDOTACC_8_CYCLES=150
REPLAY_BENCH_VDOTACC_8_INSTRET=80
REPLAY_BENCH_VDOT16ACC_CYCLES=100
REPLAY_BENCH_VDOT16ACC_INSTRET=70
STORIES_PROJECTIONS_PASS 36"""


def log(body):
    return f"Difftest enabled\n{body}\nHIT GOOD TRAP at pc = 0x80000560\n"


class LinuxProbes(unittest.TestCase):
    def test_parallel_validator_recognizes_each_suite(self):
        for name, body, line in (("counter", COUNTER, "CYCLE_DELTA_64=90"),
                                 ("acc_chain", CHAINS, "ACC_CHAIN16 3 80 176"),
                                 ("stories", STORIES, "REPLAY_BENCH_VDOTACC_8_CYCLES=150")):
            job = parse_job(f"{name}=guest.bin")
            validate(job, log(body), 0)
            for replacement in ("", line + "\n" + line):
                with self.assertRaises(ValueError):
                    validate(job, log(body.replace(line, replacement)), 0)

    def test_summary_requires_all_three_complete_runs(self):
        with TemporaryDirectory() as tmp:
            batch = Path(tmp)
            for name, body in (("counter", COUNTER), ("acc_chain", CHAINS), ("stories", STORIES)):
                (batch / f"{name}.log").write_text(log(body))
            report = summary(batch)
            self.assertIn("ACC_CHAIN_MEDIAN_CYCLES_PER_OP=2.000000", report)
            self.assertIn("ACC_CHAIN16_MEDIAN_CYCLES_PER_OP=3.000000", report)
            self.assertIn("REPLAY_VDOT16ACC_VS_RVV_WIDE=3.0000x", report)
            self.assertIn("REPLAY_VDOT16ACC_VS_VDOTACC_8=1.5000x", report)
            for name, old in (("counter", "PERF_COUNTER_SANITY_PASS"),
                              ("acc_chain", "ACC_CHAIN_PASS"),
                              ("stories", "STORIES_PROJECTIONS_PASS 36")):
                path = batch / f"{name}.log"
                original = path.read_text()
                for bad in (log(old), original * 2, original.replace("Difftest enabled", ""),
                            original.replace("0x80000560", "0xe")):
                    path.write_text(bad)
                    with self.assertRaises(ValueError):
                        summary(batch)
                path.write_text(original)

    def test_counter_matches_guest_contract(self):
        # A longer loop need only retire more instructions, not take more cycles.
        check("counter", log(COUNTER))
        for bad in ("", "INSTRET_DELTA_64=30", "INSTRET_DELTA_64=0",
                    "INSTRET_DELTA_64=90\nINSTRET_DELTA_64=100"):
            with self.assertRaises(ValueError):
                check("counter", log(COUNTER.replace("INSTRET_DELTA_64=100", bad)))

    def test_serial_and_batched_jobs_use_distinct_images(self):
        for parallel in (False, True):
            with self.subTest(parallel=parallel), TemporaryDirectory() as tmp:
                root = Path(tmp)
                scripts = root / "scripts"
                scripts.mkdir()
                shutil.copy(ROOT / "scripts/run_all_linux.sh", scripts)
                # Use only temporary stand-ins. A "binary" records its build inputs.
                (scripts / "xs_runtime.sh").write_text("""
xs_find_runtime() { EMU=stub; NEMU_SO=stub; }
xs_build() {
    if [[ "$1" == tests/stories ]]; then test -s "$1/step.inc" || return 1; fi
    echo "$1 $2" > "$XS_IMAGE_OUT"
}
xs_difftest() { cp "$2" "$3"; }
""")
                (scripts / "sim_batch.py").write_text("""
from pathlib import Path
import sys
batch = Path(sys.argv[3])
batch.mkdir()
for spec in sys.argv[4:]:
    job, image = spec.split("=", 1)
    name, estimate = job.split(":")
    assert int(estimate) > 0
    (batch / (name + ".log")).write_bytes(Path(image).read_bytes())
""")
                for name in ("gen_cases", "check_finals", "parse_latency", "summarize_random",
                             "summarize_gemv", "summarize_probes"):
                    (scripts / f"{name}.py").touch()
                random = root / "tests/random"
                random.mkdir(parents=True)
                for file in ("Makefile", "main_random.c", "vdot.S"):
                    (random / file).touch()
                stories = root / "tests/stories"
                stories.mkdir()
                for file in ("prepare_step.py", "step.inc.gz"):
                    shutil.copy(ROOT / "tests/stories" / file, stories)
                out = root / "result logs"
                env = dict(PATH=os.environ["PATH"], AM_HOME=tmp, XS_RESULTS=str(out),
                           EMU_T4="stub" if parallel else "")
                run = subprocess.run(["bash", "scripts/run_all_linux.sh"], cwd=root, env=env,
                                     capture_output=True, text=True, timeout=30)
                self.assertEqual(run.returncode, 0, run.stderr)
                for name, expected in (("counter", "tests/counter Makefile"),
                                       ("latency", "tests/latency Makefile"),
                                       ("acc_chain", "tests/latency Makefile.acc"),
                                       ("stories", "tests/stories Makefile")):
                    self.assertEqual((out / f"{name}_run.log").read_text().strip(), expected)
                    self.assertTrue((out / f"{name}_build.log").is_file())
                self.assertTrue((out / "PROBES_SUMMARY.txt").is_symlink())

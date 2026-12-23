from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

import gen_figures as figures


class FigureTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.report = self.work / "SYNTHESIS_LIB_RESULT.txt"
        self.log = self.work / "tiny<&>.log"
        self.log.write_text(
            "LLM_SCALAR_CYCLES=510200\nLLM_RVV_CYCLES=120018\nLLM_VDOT_CYCLES=100080\n"
            "LLM_VDOTACC_CYCLES=60009\nLLM_TOKEN_MISMATCH=0\nLLM_LOGIT_MISMATCH=0\n"
            "TINY_LLM_ALL_PASS\nHIT GOOD TRAP\n")
        self.report.write_text(f"{figures.DUT}|area_um2=6543|delay_ps=978.54\n"
                               "v1|area_um2=3012|delay_ps=1695\n")

    def test_inputs_drive_all_three_figures(self):
        out = self.work / "charts"
        args = ["--synth", str(self.work), "--perf-log", str(self.log), "--out", str(out)]
        figures.main(args)
        charts = {p.stem: "".join(ET.parse(p).getroot().itertext()) for p in out.glob("*.svg")}
        self.assertEqual(len(charts), 3)
        self.assertIn("978.54 ps", charts["vimacu_vdot16_datapath"])
        self.assertIn("6,543.00", charts["ppa_pareto_nangate45"])
        self.assertIn("2.00×", charts["perf_comparison"])
        self.assertNotIn("90,000", charts["perf_comparison"])
        self.log.write_text(self.log.read_text().replace("60009", "40006"))
        self.report.write_text(self.report.read_text().replace("978.54", "915.63"))
        figures.main(args)
        self.assertIn("3.00×", (out / "perf_comparison.svg").read_text())
        for name in ("ppa_pareto_nangate45", "vimacu_vdot16_datapath"):
            self.assertIn("915.63", (out / (name + ".svg")).read_text())

    def test_invalid_inputs(self):
        log = self.log.read_text()
        for bad in (log.replace("HIT GOOD", "HIT BAD"), log.replace("60009", "0"),
                    log + "LLM_RVV_CYCLES=1\n", log.replace("MISMATCH=0", "MISMATCH=1")):
            self.log.write_text(bad)
            with self.assertRaises(ValueError):
                figures.cycles(self.log)
        report = self.report.read_text()
        for bad in (report * 2, report.replace("978.54", "nan"), report.replace("6543", "-3"),
                    report.replace(figures.DUT, "wrong")):
            self.report.write_text(bad)
            with self.assertRaises(ValueError):
                figures.synthesis(self.report)
        with self.assertRaises(ValueError):
            figures.datapath({figures.DUT: (1, 1)}, self.report)

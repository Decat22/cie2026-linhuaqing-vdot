import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import sim_monitor as monitor


class MonitorTests(unittest.TestCase):
    def test_format_cpu_set(self):
        self.assertEqual(monitor.format_cpu_set([]), "-")
        self.assertEqual(monitor.format_cpu_set({3}), "3")
        self.assertEqual(monitor.format_cpu_set({0, 1, 2, 3, 6, 7, 9}), "0-3,6-7,9")

    def test_emu_affinity_hint(self):
        rows = " 101 emu_t4\n 102 emu\n 103 bash\n"
        with patch.object(monitor.subprocess, "check_output", return_value=rows), \
                patch.object(monitor.os, "sched_getaffinity", side_effect=[{0, 1, 2, 3}, {4, 5, 6, 7}], create=True):
            self.assertEqual(monitor.emu_snapshot(), ["emu_t4[101] 0-3", "emu[102] 4-7"])

    def test_emu_affinity_hint_ignores_vanished_process(self):
        with patch.object(monitor.subprocess, "check_output", return_value=" 101 emu_t4\n"), \
                patch.object(monitor.os, "sched_getaffinity", side_effect=ProcessLookupError(), create=True):
            self.assertEqual(monitor.emu_snapshot(), [])

    def test_queued_complete_and_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            p = d / "vdotacc.log"
            (d / "build.log").touch()
            (d / "gemv_run.log").touch()
            p.write_text("MODEL_BEGIN 3\n")
            self.assertEqual(monitor.suite_paths(d), [d / "gemv_run.log", p])
            (d / "batch.jobs").write_text("vdotacc\nanother\n")
            self.assertEqual(monitor.suite_paths(d), [p, d / "another.log"])
            self.assertEqual(monitor.inspect_log(d / "another.log")[1], "WAIT")
            p.write_text("MODEL_PASS 3 1000 712\nHIT GOOD TRAP\n")
            self.assertEqual(monitor.inspect_log(p)[1], "RUN ")
            p.with_suffix(".exit").write_text("0\n")
            self.assertEqual(monitor.inspect_log(p)[3], "model=1000 instret=712")
            p.with_suffix(".exit").write_text("2\n")
            self.assertEqual(monitor.inspect_log(p)[1], "FAIL")
            p.with_suffix(".exit").write_text("0\n")
            p.write_text("ABORT at pc = 0xaffe\nHIT GOOD TRAP\n")
            self.assertEqual(monitor.inspect_log(p)[1], "FAIL")

    def test_box_width(self):
        rows = monitor.draw_box("RUN", [monitor.C_RED + "a" * 200, "b"], 50)
        self.assertEqual([len(monitor.strip_ansi(row)) for row in rows], [52]*4)

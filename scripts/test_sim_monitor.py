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
            self.assertEqual(monitor.emu_snapshot(), {"101": ("emu_t4", "0-3"), "102": ("emu", "4-7")})

    def test_emu_affinity_hint_ignores_vanished_process(self):
        with patch.object(monitor.subprocess, "check_output", return_value=" 101 emu_t4\n"), \
                patch.object(monitor.os, "sched_getaffinity", side_effect=ProcessLookupError(), create=True):
            self.assertEqual(monitor.emu_snapshot(), {})

    def test_thread_group_and_elapsed(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp) / "job.log"
            pidfile = job.with_suffix(".pid")
            pidfile.write_text("101\n")
            now = pidfile.stat().st_mtime + 125
            self.assertEqual(monitor.job_details(job, {}, now), "")
            for mask, group in [("0-3", "P"), ("8-11", "E"), ("3-6", "?")]:
                processes = {"101": ("emu_t4", mask)}
                self.assertEqual(monitor.job_details(job, processes, now),
                                 f"{group} {mask}  pid=101  02:05")

    def test_cycle_count_and_verdict_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.log"
            path.write_text("HIT GOOD TRAP\ncycleCnt = 100,234, IPC = 0.80\n")
            self.assertEqual(monitor.inspect_log(path)[3], "cycles=100,234")
            path.with_suffix(".verdict").write_text("FAIL\n")
            self.assertEqual(monitor.inspect_log(path)[1], "FAIL")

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
            self.assertEqual(monitor.inspect_log(p)[3], "validating")
            p.with_suffix(".verdict").write_text("PASS\n")
            self.assertEqual(monitor.inspect_log(p)[3], "model=1000 instret=712")
            p.with_suffix(".exit").write_text("2\n")
            self.assertEqual(monitor.inspect_log(p)[1], "FAIL")
            p.with_suffix(".exit").write_text("0\n")
            p.write_text("ABORT at pc = 0xaffe\nHIT GOOD TRAP\n")
            self.assertEqual(monitor.inspect_log(p)[1], "FAIL")

    def test_box_width(self):
        rows = monitor.draw_box("RUN", [monitor.C_RED + "a" * 200, "b"], 50)
        self.assertEqual([len(monitor.strip_ansi(row)) for row in rows], [52]*4)

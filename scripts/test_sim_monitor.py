import json
import os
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
                patch.object(Path, "glob", return_value=[]), \
                patch.object(monitor.os, "sched_getaffinity", side_effect=[{0, 1, 2, 3}, {4, 5, 6, 7}], create=True):
            self.assertEqual(monitor.emu_snapshot(), {"101": ("emu_t4", "0-3"), "102": ("emu", "4-7")})

    def test_emu_affinity_hint_ignores_vanished_process(self):
        with patch.object(monitor.subprocess, "check_output", return_value=" 101 emu_t4\n"), \
                patch.object(monitor.os, "sched_getaffinity", side_effect=ProcessLookupError(), create=True):
            self.assertEqual(monitor.emu_snapshot(), {})

    def test_worker_affinity_mismatch_and_exiting_thread(self):
        workers = [Path(str(tid)) for tid in (101, 102, 103, 104)]
        with patch.object(Path, "glob", return_value=workers), \
                patch.object(monitor.os, "sched_getaffinity", create=True,
                             side_effect=[set(range(4)), set(range(4)), ProcessLookupError(),
                                          set(range(4, 8))]):
            self.assertEqual(monitor.thread_affinity("101"), "MIXED 0-3/4-7")

    def test_queue_and_run_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(monitor.batch_times(root, 62, 1), "Elapsed 01:01")
            for name, stamp, timing in [
                ("batch.jobs", 10, "Run 00:00  Queue 02:00"),
                ("batch.pid", 11, "Run 00:00  Queue 02:00"),
                ("job.pid", 75, "Run 00:55  Queue 01:05"),
                ("batch.started", 70, "Run 01:00  Queue 01:00"),
                ("batch.exit", 99, "Run 00:29  Queue 01:00"),
            ]:
                (root / name).touch()
                os.utime(root / name, (stamp, stamp))
                self.assertEqual(monitor.batch_times(root, 130, 1), timing)

    def test_compact_view_keeps_all_active_slots(self):
        rows = [f"job{i}" for i in range(24)]
        stats = [(None, s) for s in ["PASS"] * 10 + ["WAIT"] * 10 + ["FAIL"] + ["RUN "] * 3]
        visible = monitor.visible_suites(rows, stats, 5)
        self.assertEqual(visible[:4], ["job21", "job22", "job23", "job20"])
        self.assertIn("20 more", visible[-1])
        self.assertEqual(monitor.visible_suites(rows, stats, 3), rows[-3:])
        self.assertEqual(monitor.visible_suites(rows, stats, 24), rows)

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
            for mask, group in [("1", "P"), ("4", "E"), ("11", "E"), ("15", "?")]:
                processes = {"101": ("emu", mask)}
                self.assertEqual(monitor.job_details(job, processes, now),
                                 f"{group} {mask}  pid=101  02:05")

    def test_short_terminal_shows_every_worker_including_mixed_masks(self):
        stats = [(f"job{i}", status, monitor.C_BLUE, "starting", 0) for i, status in
                 enumerate(["PASS", "WAIT", "FAIL", "RUN ", "RUN ", "RUN "])]
        logs = [Path(f"job{i}.log") for i in range(len(stats))]
        details = ("P 0-3  pid=101  02:31", "E 4-7  pid=102  02:30",
                   "? MIXED 8-11/0-3  pid=103  02:29")
        for height in (1, 4, 5, 8, 17):
            with patch.object(monitor, "job_details", side_effect=details):
                view = monitor.compact_view(40, height, "1/6 PASS  1 FAIL", stats,
                                            logs, {}, 0, "CPU 99%", "MOVE job3")
            self.assertLessEqual(len(view), height)
            self.assertTrue(all(len(monitor.strip_ansi(line)) <= 40 for line in view))
            if height >= 4:
                text = "\n".join(view)
                for name in ("job3", "job4", "job5", "P 0-3", "E 4-7", "MIXED"):
                    self.assertIn(name, text)

    def test_multi_batch_snapshot_and_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            current = root / "sim-current"
            index = root / ".sim-pool" / "active.json"
            index.parent.mkdir()
            first, second = root / "a", root / "b"
            for directory in [first, second]:
                directory.mkdir()
                (directory / "batch.jobs").write_text("vdotacc\n")
            current.symlink_to(first)
            self.assertEqual(monitor.live_directories(current), [first])
            index.write_text(json.dumps([str(first), str(second)]))
            self.assertEqual(monitor.live_directories(current), [first, second])
            self.assertEqual(monitor.live_directories(second), [second])
            (second / "batch.events").write_text("12:00:00 MOVE vdotacc cpu=4-7->0-3\n12:00:00 PASS test\n")
            self.assertEqual(monitor.latest_event([first, second]),
                             "b  12:00:00 PASS test  ·  12:00:00 MOVE vdotacc cpu=4-7->0-3")
            index.write_text("[]")
            self.assertEqual(monitor.live_directories(current), [first])

    def test_cycle_count_and_verdict_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.log"
            path.write_text("HIT GOOD TRAP\ncycleCnt = 100,234, IPC = 0.80\n")
            self.assertEqual(monitor.inspect_log(path)[3], "cycles=100,234")
            path.with_suffix(".verdict").write_text("FAIL\n")
            self.assertEqual(monitor.inspect_log(path)[1], "FAIL")

    def test_failed_launch_and_double_trap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.log"
            path.with_suffix(".exit").write_text("125\n")
            self.assertEqual(monitor.inspect_log(path)[1], "FAIL")
            path.with_suffix(".exit").write_text("0\n")
            path.write_text("Difftest enabled\nHIT GOOD TRAP at pc = 0xe\n")
            self.assertIn("pc=0xe", monitor.inspect_log(path)[3])
            path.write_text("Difftest enabled\nHIT GOOD TRAP at pc = 0xede8\n")
            self.assertEqual(monitor.inspect_log(path)[1], "PASS")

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

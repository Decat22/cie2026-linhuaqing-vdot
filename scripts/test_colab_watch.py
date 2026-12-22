import argparse
import contextlib
import io
import sys
import unittest
from unittest.mock import patch

import colab_watch as watcher


class ProbeTests(unittest.TestCase):
    def test_probe(self):
        cmd = watcher.probe_command("existing", "id.pub", "/content/my run")
        self.assertEqual(cmd[:-1], ["colab", "ssh", "-s", "existing", "--identity", "id.pub", "--"])
        self.assertIn("cd -- '/content/my run'", cmd[-1])

    def test_timeout(self):
        self.assertEqual(watcher.run([sys.executable, "-c", "import time;time.sleep(5)"], .1),
                         (124, ""))

    def test_failure_queries_allocation_only(self):
        args = argparse.Namespace(session="active", root="/content", identity="key.pub",
                                  interval=1, timeout=20, once=False)
        with patch.object(watcher, "stream", return_value=255) as stream, \
                patch.object(watcher, "run", return_value=(0, "")) as run, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(watcher.watch(args), 1)
            self.assertEqual(stream.call_count, 1)
            self.assertIn("while :; do", stream.call_args.args[0][-1])
            self.assertEqual([c.args[0][1] for c in run.call_args_list], ["sessions", "usage"])

    def test_single_channel(self):
        heartbeat = "echo boot=a; echo DCIE_HEARTBEAT; "
        for tail, code in [("sleep 5", 124), ("exit 0", 255),
                           ("echo boot=b; echo DCIE_HEARTBEAT", 1)]:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(watcher.stream(["sh", "-c", heartbeat*2 + tail], .1, .2), code)

    def test_job_lifecycle(self):
        def feed(*frames):
            script = "".join(f"echo boot=a; echo '{line}'; echo DCIE_HEARTBEAT; " for line in frames)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return watcher.stream(["sh", "-c", script], .2, .5)

        tick = "DCIE_CPU=123 45"
        self.assertEqual(feed(tick, tick, "DCIE_CPU=123 46", "DCIE_EXIT=0"), 0)
        self.assertEqual(feed(tick, "DCIE_EXIT=137"), 2)
        self.assertEqual(feed(tick, "DCIE_CPU="), 3)
        self.assertEqual(feed(tick, "DCIE_CPU=124 47"), 3)
        self.assertEqual(feed(*([tick]*4)), 3)

    def test_status_path(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "job's exit"
            path.write_text("137\n")
            self.assertEqual(watcher.run(["sh", "-c", watcher.job_probe(1, path)], 2),
                             (0, "DCIE_EXIT=137\n"))
            path.write_text("unknown")
            self.assertEqual(watcher.run(["sh", "-c", watcher.job_probe(1, path)], 2)[0], 6)

    def test_parallel_jobs(self):
        def feed(*frames):
            monitor = watcher.JobMonitor(("1", "2"), 2)
            with contextlib.redirect_stderr(io.StringIO()):
                for frame in frames:
                    for i, value in enumerate(frame, 1):
                        monitor.receive(f"DCIE_PID={i}")
                        monitor.receive("DCIE_" + value)
                    status = monitor.receive("DCIE_HEARTBEAT")
                    if status is not None:
                        return status

        a, b, c = "CPU=11 4", "CPU=22 5", "CPU=22 6"
        ok = "EXIT=0"
        self.assertIsNone(feed((a, b), (ok, c)))
        self.assertEqual(feed((a, b), (ok, c), (ok, ok)), 0)
        self.assertEqual(feed((a, b), (ok, "EXIT=137")), 2)
        self.assertEqual(feed((a, b), (ok,)), 3)
        self.assertEqual(feed((a, b), (a, c), (a, ok)), 3)
        self.assertEqual(feed((a, b), (ok, c), (a, ok)), 3)
        self.assertEqual(feed((a, b), (a, "CPU=33 6")), 3)

    def test_parallel_command(self):
        args = argparse.Namespace(session="active", root="/content", identity="key.pub",
                                  interval=1, timeout=20, once=False,
                                  job=[("12", "one/run.exit"), ("24", "two/run.exit")])
        with patch.object(watcher, "stream", return_value=0) as stream:
            self.assertEqual(watcher.watch(args), 0)
            self.assertEqual(stream.call_count, 1)
            self.assertEqual(stream.call_args.kwargs["pids"], ["12", "24"])
            script = stream.call_args.args[0][-1]
            self.assertIn("DCIE_PID=12", script)
            self.assertIn("DCIE_PID=24", script)
            self.assertEqual(script.count("DCIE_HEARTBEAT"), 1)

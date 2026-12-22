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

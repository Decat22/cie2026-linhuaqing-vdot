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
        for last in [(124, ""), (255, ""), (0, "boot=b"), (0, "")]:
            with patch.object(watcher, "run", side_effect=[
                    (0, "boot=a"), last, (0, ""), (0, "")]) as run, patch("time.sleep"), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(watcher.watch(args), 1)
                self.assertEqual([c.args[0][1] for c in run.call_args_list],
                                 ["ssh", "ssh", "sessions", "usage"])

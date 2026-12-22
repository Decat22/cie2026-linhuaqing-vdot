from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest


class Job(unittest.TestCase):
    def test_detached_status(self):
        script = Path(__file__).with_name("start_job.py")
        with tempfile.TemporaryDirectory() as tmp:
            for n, (cmd, status) in enumerate([
                    (["sh", "-c", 'echo $$; echo "$1" >&2; exit 7', "job", "a b"], 7),
                    (["sh", "-c", "kill -TERM $$"], 143),
                    (["/missing/command"], 127)]):
                out = Path(tmp) / f"run {n}"
                args = [sys.executable, script, out, *cmd]
                proc = subprocess.run(args, capture_output=True, timeout=5)
                self.assertEqual(proc.returncode == 0, status != 127)
                for _ in range(100):
                    if (out / "run.exit").exists():
                        break
                    time.sleep(.02)
                self.assertEqual((out / "run.exit").read_text(), f"{status}\n")
                if n == 0:
                    self.assertEqual((out / "run.log").read_text(),
                                     (out / "run.pid").read_text() + "a b\n")
                self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
                self.assertEqual((out / "run.exit").read_text(), f"{status}\n")

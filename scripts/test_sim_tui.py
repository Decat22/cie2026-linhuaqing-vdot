"""Exercise remote argument quoting with a local stand-in for ssh."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class SimMonitorCommand(unittest.TestCase):
    def test_destination_key_paths_and_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = "work tree & data"
            logs = "logs/$(echo unexpected)"
            (root / repo).mkdir()
            fake = root / "ssh"
            fake.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
            fake.chmod(0o700)
            env = dict(HOME=tmp, PATH=tmp + os.pathsep + os.environ["PATH"],
                       SIM_SSH_HOST="user@example.invalid", SIM_SSH_KEY="my key",
                       SIM_SSH_PORT="2211", SIM_REMOTE_DIR="~/" + repo, SIM_LOG_DIR=logs)
            for flag in ("--once", "--wait", "--wait-all", ""):
                output = subprocess.check_output(
                    ["bash", str(Path(__file__).with_name("sim_tui.sh"))] + ([flag] if flag else []),
                    env=env, text=True).splitlines()
                self.assertEqual(output[-7:-1], ["-i", "my key", "-p", "2211", "--", env["SIM_SSH_HOST"]])
                command = 'python3() { printf "%s\\n" "$@"; }\n' + output[-1]
                args = subprocess.check_output(["bash", "-c", command], env=env, text=True).splitlines()
                if flag.startswith("--wait"):
                    self.assertEqual(args, ["scripts/sim_batch.py", flag, logs])
                else:
                    self.assertEqual(args, ["scripts/sim_monitor.py", "--log-dir", logs, flag or "--follow"])

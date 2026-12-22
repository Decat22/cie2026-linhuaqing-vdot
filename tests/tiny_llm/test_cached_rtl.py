import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cached_rtl import run


class CacheTests(unittest.TestCase):
    def test_reuse_requires_same_inputs_and_valid_log(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cache, emu, ref = root / "cache", root / "emu", root / "ref"
            emu.write_bytes(b"emu")
            ref.write_bytes(b"ref")
            good = (b"Difftest enabled.\nMODEL_BEGIN 0\nTOKENS 14 31 6 29\n"
                    b"MODEL_PASS 0 660536 2437899\nHIT GOOD TRAP\n")

            def simulate(cmd, stdout, stderr):
                stdout.write(good)
                return subprocess.CompletedProcess(cmd, 0)

            def invoke(index, image=b"image"):
                output = root / str(index)
                output.mkdir()
                (output / "scalar.bin").write_bytes(image)
                self.assertEqual(run(cache, output, "scalar", emu, ref, ["--no-snapshot"]), 0)
                self.assertEqual((output / "scalar.log").read_bytes(), good)
                return (output / "scalar.reused").exists()

            with patch("cached_rtl.subprocess.run", side_effect=simulate) as launch:
                self.assertFalse(invoke(0))
                self.assertTrue(invoke(1))
                next(cache.glob("*.log")).write_bytes(b"truncated")
                self.assertFalse(invoke(2))
                self.assertFalse(invoke(3, b"another"))
                for i, path in enumerate((emu, ref, root / "constantin.txt"), 4):
                    path.write_bytes(b"modified")
                    self.assertFalse(invoke(i))
                self.assertEqual(launch.call_count, 6)

    def test_incomplete_output_never_published(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            image = root / "scalar.bin"
            image.write_bytes(b"model")
            with patch("cached_rtl.subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
                with self.assertRaises(ValueError):
                    run(root / "cache", root, "scalar", image, image, [])
            self.assertFalse(list((root / "cache").glob("*.log")))

from pathlib import Path
import tarfile
import tempfile
import unittest

from kernel_sources import ROOT, STEP, pack, sources


class KernelSources(unittest.TestCase):
    def test_pair_headers_and_asm(self):
        names = set(map(str, sources(ROOT)))
        for name in ("sw/include/xs_vdot.h", "tests/gemv/schedule.inc",
                     "tests/tiny_llm/rvv_wide.S", "tests/tiny_llm/post.h",
                     "tests/tiny_llm/panel_test.c", "tests/tiny_llm/panel64.S",
                     "tests/tiny_llm/scores_rvv_test.c", "tests/tiny_llm/scores_test.c",
                     "tests/tiny_llm/scores_rvv.S", "tests/tiny_llm/scores.h",
                     "tests/latency/acc_test.c", "tests/latency/acc.S"):
            self.assertIn(name, names)
        self.assertFalse(any(n.startswith("tests/stories/") for n in names))

    def test_generated_fixture_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            step = Path(tmp) / "external.inc"
            with self.assertRaises(FileNotFoundError):
                sources(ROOT, step)
            step.write_bytes(b"fixture")
            dest = Path(tmp) / "fixture.tar.gz"
            files = sources(ROOT, step)
            pack(dest, files)
            with tarfile.open(dest) as tar:
                self.assertEqual(tar.getnames(), sorted(map(str, files)))
                self.assertEqual(tar.extractfile(str(STEP)).read(), b"fixture")
                self.assertIn("tests/stories/project64.S", tar.getnames())
                self.assertIn("tests/stories/check_replay.py", tar.getnames())
                self.assertIn("tests/stories/vdot16_kernels.S", tar.getnames())
                self.assertIn("tests/tiny_llm/vdot16_kernels.S", tar.getnames())
            with self.assertRaises(FileExistsError):
                pack(dest, files)

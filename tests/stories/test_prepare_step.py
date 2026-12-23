import gzip
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from prepare_step import STEP_SHA256, prepare


class PrepareStep(unittest.TestCase):
    def test_unpack_and_reuse(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            step = folder / "step.inc"
            archive = folder / "step.inc.gz"
            archive.write_bytes(Path(__file__).with_name(archive.name).read_bytes())
            prepare(step)
            self.assertEqual(sha256(step.read_bytes()).hexdigest(), STEP_SHA256)
            self.assertEqual(step.read_text().count(",ref"), 36)
            archive.unlink()
            prepare(step)

    def test_reject_invalid_input_without_overwriting(self):
        with TemporaryDirectory() as tmp:
            step = Path(tmp) / "step.inc"
            step.with_suffix(".inc.gz").write_bytes(gzip.compress(b"truncated"))
            with self.assertRaises(ValueError):
                prepare(step)
            self.assertFalse(step.exists())
            step.write_text("unrelated")
            with self.assertRaises(ValueError):
                prepare(step)
            self.assertEqual(step.read_text(), "unrelated")

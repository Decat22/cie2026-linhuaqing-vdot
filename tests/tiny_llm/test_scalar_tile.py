import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).parent


class ScalarTileTests(unittest.TestCase):
    def test_tiles_match_scalar_reference(self):
        cc = os.environ.get("CC", "cc")
        with tempfile.TemporaryDirectory() as td:
            for tile in (2, 4, 8):
                binary = Path(td) / f"scalar-tile-{tile}"
                subprocess.run([
                    cc, "-O2", "-Wall", "-Werror", "-fsanitize=undefined",
                    f"-DSCALAR_TILE={tile}", "-I", str(ROOT),
                    str(ROOT / "test_scalar_tile.c"), "-o", str(binary),
                ], check=True)
                subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()

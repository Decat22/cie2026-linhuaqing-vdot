"""Check the C panel dispatcher on the host with scalar kernel stand-ins."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np

from export_step import export
from reference import SHAPES

HOST = """
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#define TINY_LLM_PROJECTION_H
static void xs_enable_vector(void) {}
#define KERNEL(fn, k) \\
void fn(const int8_t *w, const int8_t *x, int32_t *y, size_t m) { \\
    for (size_t i = 0; i < m; ++i) { \\
        y[i] = 0; \\
        for (size_t j = 0; j < k; ++j) y[i] += w[i*k+j] * x[j]; \\
    } \\
}
KERNEL(cie_rvv64, 64)
KERNEL(cie_project64, 64)
KERNEL(cie_rvv128, 128)
KERNEL(cie_reuse128, 128)
KERNEL(cie_project64_v16, 64)
KERNEL(cie_reuse128_v16, 128)
"""


class Replay(unittest.TestCase):
    def test_c_dispatch(self):
        rng = np.random.default_rng(23)
        weights = {key: rng.standard_normal(shape, dtype=np.float32) * .1
                   for key, shape in SHAPES.items()}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "klib.h").write_text(HOST)
            export(weights, folder / "step.inc")
            source = Path(__file__).resolve().with_name("replay.c")
            # Copy so a locally generated step.inc cannot shadow this fixture.
            (folder / "replay.c").write_bytes(source.read_bytes())
            subprocess.run(["cc", "-Wall", "-Werror", "-I.", "-I", source.parent,
                            "replay.c", "-o", "check"], cwd=folder, check=True)
            self.assertEqual(subprocess.check_output([folder / "check"]),
                             b"STORIES_PROJECTIONS_PASS 36\n")
            for symbol, width in (("cie_project64_v16", 64), ("cie_reuse128_v16", 128)):
                with self.subTest(symbol=symbol):
                    bad = HOST.replace(f"KERNEL({symbol}, {width})", f"KERNEL({symbol}, 1)")
                    (folder / "klib.h").write_text(bad)
                    subprocess.run(["cc", "-I.", "-I", source.parent, "replay.c", "-o", "check"],
                                   cwd=folder, check=True)
                    proc = subprocess.run([folder / "check"], capture_output=True)
                    self.assertEqual(proc.returncode, 1)
                    self.assertRegex(proc.stdout, rb"^STORIES_FAIL [0-9]+ 2 [0-9]+")

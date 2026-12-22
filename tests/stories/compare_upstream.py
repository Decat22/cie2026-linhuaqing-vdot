"""Cross-check host FP32 logits against a pinned llama2.c translation unit."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from reference import infer, load

RUN_SHA = "9c4f2d5c6ae01b71726d1cc37530d71e60bff0ec7cc012565f16a43c1ca658bd"
DRIVER = """
#define TESTING
#include "run.c"
int main(int argc, char **argv) {
    Transformer t;
    build_transformer(&t, argv[1]);
    int id = 1;
    for (int pos = 0; pos < atoi(argv[2]); ++pos) {
        float *logits = forward(&t, id, pos);
        if (fwrite(logits, sizeof(float), 512, stdout) != 512) return 1;
        id = 0;
        for (int i = 1; i < 512; ++i)
            if (logits[i] > logits[id]) id = i;
    }
    free_transformer(&t);
    return 0;
}
"""


def compare(checkpoint, upstream, steps):
    source = upstream.read_bytes()
    if hashlib.sha256(source).hexdigest() != RUN_SHA:
        raise ValueError("unexpected run.c")
    ours = np.stack(list(infer(load(checkpoint), steps)))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "run.c").write_bytes(source)
        (root / "driver.c").write_text(DRIVER)
        subprocess.run(["cc", "-O2", "driver.c", "-lm", "-o", "driver"], cwd=root, check=True)
        data = subprocess.check_output([root / "driver", checkpoint.resolve(), str(steps)])
    other = np.frombuffer(data, dtype=np.float32).reshape(steps, 512)
    np.testing.assert_array_equal(ours.argmax(axis=1), other.argmax(axis=1))
    np.testing.assert_allclose(ours, other, rtol=0, atol=0.001, equal_nan=False)
    print("FP32 logits", ours.size, "max absolute error", float(np.abs(ours-other).max()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("--steps", type=int, default=32)
    args = parser.parse_args()
    compare(args.checkpoint, args.upstream, args.steps)

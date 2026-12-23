"""Verify the BOS replay fixture, unpacking it on a fresh checkout."""
import gzip
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import zlib


# export_step.py on the checkpoint pinned by reference.py, then gzip -n -9.
STEP_SHA256 = "16c72e23691367214c16fe7804048dab005d0fd3512bae85060a4a095294cf20"


def prepare(step):
    if step.exists():
        if sha256(step.read_bytes()).hexdigest() != STEP_SHA256:
            raise ValueError(f"Unexpected {step}. Move it aside to restore the bundled replay.")
        return
    archive = step.with_suffix(".inc.gz")
    data = gzip.decompress(archive.read_bytes())
    if sha256(data).hexdigest() != STEP_SHA256:
        raise ValueError(f"Unexpected Stories replay in {archive}")
    # Concurrent runners must never see a partially written include.
    with TemporaryDirectory(dir=step.parent) as tmp:
        staged = Path(tmp) / step.name
        staged.write_bytes(data)
        staged.replace(step)


if __name__ == "__main__":
    try:
        prepare(Path(__file__).resolve().with_name("step.inc"))
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        raise SystemExit(f"Stories preparation failed: {exc}")

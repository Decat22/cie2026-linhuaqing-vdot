"""Reuse validated Tiny-LLM DiffTest logs within a fixed runtime environment."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from check_model import BACKENDS, validate
from oracle import generate, weights


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cache, output, name, emu, ref, flags):
    image = output / f"{name}.bin"
    log = output / f"{name}.log"
    constants = emu.parent / "constantin.txt"
    inputs = [image, emu, ref]
    if constants.exists():
        inputs.append(constants)
    spec = [name, flags, str(emu.resolve()), str(ref.resolve()), *map(digest, inputs)]
    key = hashlib.sha256(json.dumps(spec).encode()).hexdigest()
    tokens = " ".join(str(tok) for tok, _ in generate(weights()))

    def check(data):
        validate(data.decode(errors="replace"), "0", BACKENDS.index(name), tokens)

    cache.mkdir(parents=True, exist_ok=True)
    entry = cache / f"{key}.log"
    with (cache / f"{key}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if entry.is_file():
            checksum, _, data = entry.read_bytes().partition(b"\n")
            if hashlib.sha256(key.encode() + data).hexdigest().encode() == checksum:
                try:
                    check(data)
                except ValueError:
                    pass
                else:
                    log.write_bytes(data)
                    (output / f"{name}.reused").write_text(str(entry.resolve()) + "\n")
                    print(f"{name}: reused DiffTest log {entry}", flush=True)
                    return 0

        with log.open("wb") as stream:
            result = subprocess.run([str(emu), "-i", str(image), *flags, f"--diff={ref}"],
                                    stdout=stream, stderr=subprocess.STDOUT)
        if result.returncode:
            return result.returncode
        data = log.read_bytes()
        check(data)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as tmp:
            tmp.write(hashlib.sha256(key.encode() + data).hexdigest().encode() + b"\n")
            tmp.write(data)
        os.replace(tmp.name, entry)
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("name", choices=BACKENDS)
    parser.add_argument("emu", type=Path)
    parser.add_argument("ref", type=Path)
    parser.add_argument("flags", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    raise SystemExit(run(args.cache, args.output, args.name, args.emu, args.ref, args.flags))

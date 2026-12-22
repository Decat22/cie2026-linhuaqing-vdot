"""Collect the paired kernel and optional Stories replay sources for Colab."""
import argparse
from pathlib import Path
import re
import tarfile

ROOT = Path(__file__).resolve().parents[1]
KERNELS = ("tests/tiny_llm/Makefile.sum_pair", "tests/tiny_llm/Makefile.backend_pair",
           "tests/tiny_llm/Makefile.scores_rvv", "tests/latency/Makefile.acc",
           "tests/tiny_llm/Makefile.panel")
STORIES = "tests/stories/Makefile"
STEP = Path("tests/stories/step.inc")


def sources(root, step=None):
    root = root.resolve()
    files = {}

    def collect(path):
        name = path.resolve().relative_to(root)
        if name in files:
            return
        src = step if name == STEP else root / name
        if not src or not src.is_file():
            raise FileNotFoundError(name)
        files[name] = src
        if name == STEP:
            return
        text = src.read_text()
        if name.name.startswith("Makefile"):
            match = re.findall(r"^SRCS\s*=\s*(.+)$", text, re.M)
            if len(match) != 1 or any(c in match[0] for c in "$\\"):
                raise ValueError(f"expected literal SRCS in {name}")
            deps = match[0].split()
        else:
            deps = re.findall(r'^\s*#\s*include\s*"([^"]+)"', text, re.M)
        for dep in deps:
            collect(src.parent / dep)

    for makefile in KERNELS:
        collect(root / makefile)
    if step is not None:
        collect(root / STORIES)
        collect(root / "tests/stories/check_replay.py")
    files[Path("tests/tiny_llm/check_kernel_pair.py")] = root / "tests/tiny_llm/check_kernel_pair.py"
    return files


def pack(output, files):
    with tarfile.open(output, "x:gz", dereference=True) as archive:
        for name, src in sorted(files.items()):
            archive.add(src, arcname=str(name), recursive=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--step", type=Path, help="include Stories replay with this generated step.inc")
    args = parser.parse_args()
    pack(args.output, sources(ROOT, args.step))

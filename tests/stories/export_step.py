"""Export every W8A8 projection from the BOS step for RVV/VDOTACC replay."""
from pathlib import Path
import argparse

import numpy as np

from reference import infer, load, quantize


def panels(w, x):
    """Pack 172 columns as 128+64 panels, with zeroes in the last 20 lanes."""
    qw, sw = quantize(w)
    qx, sx = quantize(x)
    m, k = qw.shape
    if (m, k) not in {(64, 64), (32, 64), (172, 64), (64, 172), (512, 64)}:
        raise ValueError("unsupported projection")
    rows = (m + 7) // 8 * 8
    cols = (k + 63) // 64 * 64
    pw = np.pad(qw, ((0, rows-m), (0, cols-k)))
    px = np.pad(qx, (0, cols-k))
    expected = qw.astype(np.int32) @ qx.astype(np.int32)
    result = expected.astype(np.float32) * sw * sx
    packed = np.concatenate([pw[:, :128].ravel(), pw[:, 128:].ravel()])
    return rows, cols, packed, px, np.pad(expected, (0, rows-m)), result


def export(w, output):
    records = []
    def project(matrix, vector):
        *record, result = panels(matrix, vector)
        records.append(record)
        return result

    next(infer(w, 1, project))
    if len(records) != 36:
        raise ValueError("incomplete decoder step")
    with output.open("w") as f:
        for index, (_, _, matrix, vector, expected) in enumerate(records):
            for name, data in (("w", matrix), ("x", vector), ("ref", expected)):
                dtype = "int32_t" if name == "ref" else "int8_t"
                print(f"static const {dtype} {name}{index}[] __attribute__((aligned(64))) = {{", file=f)
                for i in range(0, len(data), 32):
                    print(",".join(map(str, data[i:i+32])) + ",", file=f)
                print("};", file=f)
        print("static const struct projection cases[] = {", file=f)
        for i, (m, k, *_) in enumerate(records):
            print(f"    {{{m},{k},w{i},x{i},ref{i}}},", file=f)
        print("};", file=f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(load(args.checkpoint), args.output)

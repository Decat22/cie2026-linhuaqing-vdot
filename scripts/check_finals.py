"""Check the guest verdict, sample completeness and DiffTest termination."""
from pathlib import Path
import re
import sys

MARKERS = {
    "vdot_boundary": "VDOT_OFFICIAL_8TERM_ALL_PASS",
    "illegal_e16": "VDOT_NON_E8_ILLEGAL_PASS",
    "exceptions_and_spec": "EXCEPTIONS_AND_SPEC_ALL_PASS",
    "rvv_baseline": "RVV_BASELINE_ALL_PASS",
    "benchmark": "VDOT_PERF_FUNCTIONAL_RESULT_PASS",
    "gemv": "GEMV_ALL_PASS",
    "projection": "PROJ_PASS",
    "wide4": "WIDE_PASS",
    "tree4": "TREE_PASS",
    "wide": "WIDE_PASS",
    "tree": "TREE_PASS",
    "reuse": "REUSE_PASS",
    "scale": "SCALE_PASS",
    "mix": "MIX_PASS",
    "post": "POST_PASS",
    "scores": "SCORES_PASS",
    "tails": "TAIL_PASS dots=198 gemv=88",
    "tiny_llm": "TINY_LLM_ALL_PASS",
    "edge": "EDGE_PASS cases=19",
}
SERIES = {
    "benchmark": (5, ["CUSTOM_COMPUTE", "BASELINE_COMPUTE", "CUSTOM_E2E", "BASELINE_E2E"]),
    "gemv": (3, ["GEMV_NAIVE", "GEMV_BASELINE", "GEMV_VDOT", "GEMV_VDOTACC"]),
}


def check(name, text):
    if "HIT GOOD TRAP" not in text or re.search(r"HIT BAD TRAP|ABORT|different at pc|_FAIL\b", text):
        raise ValueError("missing good trap or DiffTest failure")
    if MARKERS[name] not in text:
        raise ValueError(f"missing {MARKERS[name]}")
    if name in ("wide", "tree", "wide4", "tree4"):
        count = 4 if name.endswith("4") else 8
        tag = name.rstrip("4").upper()
        rows = re.findall(rf"^{tag} (\d+) (\d+) (\d+) (\d+)\s*$", text, re.M)
        expected = [(k, t) for k in (64, 128) for t in range(1, count+1)]
        if [(int(k), int(t)) for k, t, _, _ in rows] != expected:
            raise ValueError("missing or unexpected projection sample")
        if any(min(int(a), int(b)) <= 0 for _, _, a, b in rows):
            raise ValueError("invalid projection cycles")
    if name == "reuse":
        rows = re.findall(r"^REUSE (\d+) (\d+) (\d+)\s*$", text, re.M)
        if [int(i) for i, _, _ in rows] != list(range(6)):
            raise ValueError("missing or duplicate panel reuse sample")
        if any(min(int(a), int(b)) <= 0 for _, a, b in rows):
            raise ValueError("invalid panel reuse timing")
    if name == "scale":
        rows = re.findall(r"^SCALE (\d+) (\d+)\s*$", text, re.M)
        if len(rows) != 1 or min(map(int, rows[0])) <= 0:
            raise ValueError("missing or invalid scale cycles")
    if name == "post":
        rows = re.findall(r"POST (\d+) (\d+) (\d+)", text)
        if [int(n) for n, _, _ in rows] != list(range(4)):
            raise ValueError("missing or unexpected postprocessing kernel")
        if any(min(int(a), int(b)) <= 0 for _, a, b in rows):
            raise ValueError("invalid postprocessing cycles")
    if name in ("scores", "mix"):
        tag = "MIX" if name == "mix" else "QK"
        rows = re.findall(tag + r" (\d+) (\d+) (\d+)", text)
        if [int(n) for n, _, _ in rows] != list(range(1, 9)):
            raise ValueError("missing or unexpected key-cache prefix")
        if any(min(int(a), int(b)) <= 0 for _, a, b in rows):
            raise ValueError("invalid attention cycles")
    if name == "projection":
        rows = re.findall(r"PROJ (\d+) (\d+) (\d+) (\d+)", text)
        shapes = [(int(m), int(k)) for m, k, _, _ in rows]
        if shapes != [(32, 64), (64, 64), (128, 64), (64, 128)]:
            raise ValueError("missing or unexpected projection shape")
        if any(min(int(a), int(b)) <= 0 for _, _, a, b in rows):
            raise ValueError("invalid projection cycles")
    if name == "tiny_llm":
        for key in ("LLM_TOKEN_MISMATCH", "LLM_LOGIT_MISMATCH"):
            if re.findall(key + r"=(\d+)", text) != ["0"]:
                raise ValueError(key)
    if name == "exceptions_and_spec":
        for key in ("TOTAL_CASES", "PASSED_CASES"):
            if re.findall(key + r"=(\d+)", text) != ["62"]:
                raise ValueError(key)
    if name == "gemv":
        for key in ("NAIVE", "BASE", "VDOT", "VDOTACC"):
            if re.findall(f"GEMV_MISMATCH_{key}=" + r"(\d+)", text) != ["0"]:
                raise ValueError(key)
    if name in SERIES:
        count, kernels = SERIES[name]
        for kernel in kernels:
            for metric in ("CYCLES", "INSTRET"):
                key = f"{kernel}_{metric}"
                pairs = re.findall(r"SAMPLE_(\d+)_" + key + r"=(\d+)", text)
                if [int(i) for i, _ in pairs] != list(range(count)) or any(int(n) <= 0 for _, n in pairs):
                    raise ValueError(f"incomplete or invalid {key}")


if __name__ == "__main__":
    failed = False
    for path in map(Path, sys.argv[1:]):
        suite = path.name.split("_run.log")[0]
        try:
            check(suite, path.read_text(errors="replace"))
            print(suite, "PASS")
        except (KeyError, ValueError, OSError) as exc:
            print(suite, "FAIL", exc)
            failed = True
    sys.exit(failed or len(sys.argv) == 1)

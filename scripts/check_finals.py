"""Check the guest verdict, sample completeness and DiffTest termination."""
import argparse
from pathlib import Path
import re
import sys

MARKERS = {
    "vdot_boundary": "VDOT_OFFICIAL_8TERM_ALL_PASS",
    "illegal_e16": "VDOT_NON_E8_ILLEGAL_PASS",
    "exceptions_and_spec": "EXCEPTIONS_AND_SPEC_ALL_PASS",
    "rvv_baseline": "RVV_BASELINE_ALL_PASS",
    "counter": "PERF_COUNTER_SANITY_PASS",
    "acc_chain": "ACC_CHAIN_PASS",
    "stories": "STORIES_PROJECTIONS_PASS 36",
    "benchmark": "VDOT_PERF_FUNCTIONAL_RESULT_PASS",
    "latency": "VDOT_LATENCY_RUN_COMPLETE",
    "random": "RANDOM_ALL_PASS",
    "gemv": "GEMV_ALL_PASS",
    "projection": "PROJ_PASS",
    "vdot16": "VDOT16_PASS projections=11 gate=12 prefixes=9",
    "wide4": "WIDE_PASS",
    "tree4": "TREE_PASS",
    "wide": "WIDE_PASS",
    "tree": "TREE_PASS",
    "reuse": "REUSE_PASS",
    "scale": "SCALE_PASS",
    "mix": "MIX_PASS",
    "post": "POST_PASS",
    "sum_pair": "SUM_PAIR_PASS",
    "scores": "SCORES_PASS",
    "tails": "TAIL_PASS dots=330 gemv=176",
    "tiny_llm": "TINY_LLM_ALL_PASS",
    "edge": "EDGE_PASS cases=19",
}
SERIES = {
    "benchmark": (5, ["CUSTOM_COMPUTE", "BASELINE_COMPUTE", "CUSTOM_E2E", "BASELINE_E2E"]),
}
GEMV_TIERS = ("NAIVE", "BASELINE", "RVV_WIDE", "VDOT", "VDOTACC", "VDOT16ACC")
# On a double trap the simulator can print GOOD TRAP with the reset-time
# value of a0. The guest never reached its AM termination instruction.
DOUBLE_TRAP = re.compile(r"HIT GOOD TRAP at pc\s*=\s*0x0*e\b", re.I)


def gemv_samples(text):
    """Parse the six-tier benchmark, retaining support for archived four-tier runs."""
    full = any(key in text for key in ("6-Tier", "RVV_WIDE", "VDOT16ACC"))
    tiers = GEMV_TIERS if full else ("NAIVE", "BASELINE", "VDOT", "VDOTACC")
    if text.count("GEMV_ALL_PASS") != 1 or text.count("HIT GOOD TRAP") != 1 or DOUBLE_TRAP.search(text):
        raise ValueError("missing or repeated GEMV completion")
    if text.count("Difftest enabled") != 1:
        raise ValueError("missing or repeated DiffTest startup")
    fields = {}
    for line in text.splitlines():
        if line.startswith(("GEMV_", "SAMPLE_", "SAMPLES=")) and line != "GEMV_ALL_PASS":
            key, _, value = line.partition("=")
            if key in fields or not value.isdecimal():
                raise ValueError(f"duplicate or invalid {key}")
            fields[key] = int(value)
    expected = {"GEMV_M": 16, "GEMV_K": 64, "SAMPLES": 3}
    data = {}
    for tier in tiers:
        name = "BASE" if tier == "BASELINE" else tier
        expected[f"GEMV_MISMATCH_{name}"] = 0
        data[tier] = {}
        for metric in ("CYCLES", "INSTRET"):
            samples = []
            for i in range(expected["SAMPLES"]):
                key = f"SAMPLE_{i}_GEMV_{tier}_{metric}"
                n = fields.pop(key, 0)
                if n <= 0:
                    raise ValueError(f"missing or invalid {key}")
                samples.append(n)
            data[tier][metric] = samples
    if fields != expected:
        raise ValueError("unexpected GEMV dimensions, samples or mismatches")
    return data


def check_exception_counts(text, expected=124):
    for key in ("TOTAL_CASES", "PASSED_CASES"):
        if re.findall(rf"^{key}=(.*)$", text, re.M) != [str(expected)]:
            raise ValueError(f"expected {key}={expected}")


def counter_samples(text):
    values = {}
    for line in text.splitlines():
        if line.startswith(("CYCLE_DELTA_", "INSTRET_DELTA_")):
            key, _, value = line.partition("=")
            if key in values or not re.fullmatch("[1-9][0-9]*", value):
                raise ValueError(f"invalid or repeated counter {key}")
            values[key] = int(value)
    expected = {f"{name}_DELTA_{n}" for name in ("CYCLE", "INSTRET") for n in (16, 64)}
    if values.keys() != expected or values["INSTRET_DELTA_64"] <= values["INSTRET_DELTA_16"]:
        raise ValueError("incomplete or inconsistent performance counters")
    return values


def check(name, text):
    if DOUBLE_TRAP.search(text):
        raise ValueError("trap at pc=0xe before AM exit")
    if "HIT GOOD TRAP" not in text or re.search(r"HIT BAD TRAP|ABORT|different at pc|_FAIL\b", text):
        raise ValueError("missing good trap or DiffTest failure")
    if name not in MARKERS:
        raise ValueError(f"unknown suite {name!r}, use --suite to specify one")
    if name == "tails" and re.findall(r"^TAIL_PASS.*$", text, re.M) != [MARKERS[name]]:
        raise ValueError("missing or invalid tail coverage")
    if MARKERS[name] not in text:
        raise ValueError(f"missing {MARKERS[name]}")
    if name == "stories":
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests/stories"))
        try:
            from check_replay import measurements
        finally:
            sys.path.pop(0)
        return measurements(text)
    if name == "counter" and ("CYCLE_DELTA_" in text or "INSTRET_DELTA_" in text):
        return counter_samples(text)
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
    if name == "sum_pair":
        rows = re.findall(r"^SUM_PAIR (\d+) (\d+) (\d+)$", text, re.M)
        if ([int(n) for n, _, _ in rows] != list(range(8)) or
                any(min(int(a), int(b)) <= 0 for _, a, b in rows)):
            raise ValueError("missing or invalid sum of squares samples")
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
    if name == "random":
        counts = re.findall(r"^CASE_COUNT=(\d+)$", text, re.M)
        totals = re.findall(r"^RANDOM_ALL_PASS_(\d+)_OF_(\d+)$", text, re.M)
        if len(counts) != 1 or int(counts[0]) == 0 or totals != [(counts[0], counts[0])]:
            raise ValueError("random test count mismatch")
        for key in ("RESULT_MISMATCH_COUNT", "UPPER_NOT_CLEARED_COUNT"):
            if re.findall(rf"^{key}=(\d+)$", text, re.M) != ["0"]:
                raise ValueError(key)
    if name == "acc_chain" and "ACC_CHAIN16" in text:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests/tiny_llm"))
        try:
            from check_kernel_pair import chain_pairs
        finally:
            sys.path.pop(0)
        return chain_pairs(text)
    if name == "latency":
        from parse_latency import samples
        samples(text, require_acc=True)
    if name == "exceptions_and_spec":
        check_exception_counts(text)
    if name == "gemv":
        return gemv_samples(text)
    if name in SERIES:
        count, kernels = SERIES[name]
        if name == "benchmark" and re.search(r"(?:VDOT16(?:ACC)?|BASELINE16)_COMPUTE_", text):
            results = {"VDOT16_COMPUTE": -61333, "VDOT16ACC_COMPUTE": 33 * -61333,
                       "BASELINE16_COMPUTE": -61333}
            for kernel, result in results.items():
                if re.findall(rf"^{kernel}_RESULT=(-?\d+)$", text, re.M) != [str(result)]:
                    raise ValueError(f"invalid {kernel} result")
            kernels = [*kernels, *results]
        for kernel in kernels:
            for metric in ("CYCLES", "INSTRET"):
                key = f"{kernel}_{metric}"
                pairs = re.findall(r"^SAMPLE_(\d+)_" + key + r"=(\d+)$", text, re.M)
                if [int(i) for i, _ in pairs] != list(range(count)) or any(int(n) <= 0 for _, n in pairs):
                    raise ValueError(f"incomplete or invalid {key}")


def infer_suite(path):
    return re.sub(r"(?:_run)?\.log$", "", path.name, flags=re.IGNORECASE).lower()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=sorted(MARKERS),
                        help="override the suite inferred from NAME.log or NAME_run.log")
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    failed = False
    for path in args.logs:
        suite = args.suite or infer_suite(path)
        try:
            check(suite, path.read_text(errors="replace"))
            print(suite, "PASS")
        except (ValueError, OSError) as exc:
            print(suite, "FAIL", exc)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())

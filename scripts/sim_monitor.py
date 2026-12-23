#!/usr/bin/env python3
"""
DCIE2026 — Fullscreen Modern TrueColor TUI Monitor for Parallel XiangShan x NEMU DiffTests.
Zero external dependencies (Python 3 stdlib only). Shows per-core CPU bars, RAM/Disk,
and live status/result cards for every running simulation log.
"""

import argparse
import glob
import os
import re
import shutil
import subprocess
import sys
import time

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
HIDE_CURSOR = "\033[?25l"
SHOW_CURSOR = "\033[?25h"
ALT_ENTER = "\033[?1049h"
ALT_EXIT = "\033[?1049l"
CLEAR_HOME = "\033[2J\033[H"
HOME = "\033[H"
CLR_EOL = "\033[K"


def fg(r: int, g: int, b: int) -> str:
    return f"\033[38;2;{r};{g};{b}m"


C_BORDER = fg(108, 112, 134)
C_TEXT = fg(205, 214, 244)
C_SUB = fg(166, 173, 200)
C_BLUE = fg(137, 180, 250)
C_CYAN = fg(137, 220, 235)
C_GREEN = fg(166, 227, 161)
C_YELLOW = fg(249, 226, 175)
C_PEACH = fg(250, 179, 135)
C_RED = fg(243, 139, 168)
C_TRACK = fg(69, 71, 90)


def strip_ansi(s: str) -> str:
    return re.sub(r"\033\[[0-9;]*m", "", s)


def pad_ansi(s: str, width: int) -> str:
    vis = len(strip_ansi(s))
    return s if vis >= width else s + " " * (width - vis)


def fmt_time(sec: float) -> str:
    sec = max(0, int(sec))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def grad_bar(pct: float, width: int = 24, c_start=(137, 180, 250), c_end=(166, 227, 161)) -> str:
    pct = max(0.0, min(100.0, pct))
    filled = int(round(width * pct / 100.0))
    out = []
    for i in range(width):
        if i < filled:
            t = i / max(1, width - 1)
            r = int(c_start[0] + (c_end[0] - c_start[0]) * t)
            g = int(c_start[1] + (c_end[1] - c_start[1]) * t)
            b = int(c_start[2] + (c_end[2] - c_start[2]) * t)
            out.append(f"{fg(r, g, b)}━")
        else:
            out.append(f"{C_TRACK}─")
    return "".join(out) + f"{RESET} {BOLD}{C_TEXT}{pct:5.1f}%{RESET}"


def res_colors(pct: float):
    if pct < 60.0:
        return (166, 227, 161), (137, 220, 235)
    if pct < 85.0:
        return (249, 226, 175), (250, 179, 135)
    return (250, 179, 135), (243, 139, 168)


def read_cpu_all(prev):
    cur = {}
    with open("/proc/stat") as f:
        for line in f:
            if line.startswith("cpu"):
                parts = line.split()
                name = parts[0]
                if name == "cpu" or name[3:].isdigit():
                    vals = list(map(int, parts[1:]))
                    cur[name] = (sum(vals), vals[3] + vals[4])
    if prev is None:
        return 0.0, [(k, 0.0) for k in sorted(cur, key=lambda x: -1 if x == "cpu" else int(x[3:])) if k != "cpu"], cur
    def calc(k):
        if k not in prev:
            return 0.0
        dt = cur[k][0] - prev[k][0]
        di = cur[k][1] - prev[k][1]
        return 0.0 if dt <= 0 else max(0.0, min(100.0, 100.0 * (1.0 - di / dt)))
    tot_pct = calc("cpu")
    cores = [(k, calc(k)) for k in sorted((x for x in cur if x != "cpu"), key=lambda x: int(x[3:]))]
    return tot_pct, cores, cur


def read_mem():
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            info[k] = int(v.strip().split()[0]) / 1048576.0
    tot = info["MemTotal"]
    return tot - info["MemAvailable"], tot


def inspect_log(path: str):
    name = os.path.basename(path).replace("_run.log", "")
    if not os.path.exists(path):
        return name, "WAIT", C_SUB, "queued", 0
    size = os.path.getsize(path)
    with open(path, errors="replace") as f:
        txt = f.read()
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    last = lines[-1] if lines else "running..."

    failure = re.search(r"(different at pc|ABORT at pc|HIT BAD TRAP)[^\n]*", txt)
    if failure:
        return name, "FAIL", C_RED, failure.group(0)[:48], size
    if "HIT GOOD TRAP" in txt:
        m = re.search(r"cycleCnt\s*=\s*([0-9,]+)", txt)
        cyc = f"cycles={m.group(1)}" if m else "good"
        m2 = re.search(r"TOTAL_CASES=(\d+).*?PASSED_CASES=(\d+)", txt, re.S)
        if m2:
            cyc += f"  {m2.group(2)}/{m2.group(1)}"
        return name, "PASS", C_GREEN, cyc, size
    m_t = re.findall(r"\[time=\s*(\d+)\]", txt)
    hint = f"time={m_t[-1]}" if m_t else last[:44]
    return name, "RUN ", C_CYAN, hint, size


def draw_box(title: str, rows, inner_w: int) -> list:
    top = f"{C_BORDER}╭─ {BOLD}{C_BLUE}{title}{RESET}{C_BORDER} " + "─" * max(0, inner_w - len(strip_ansi(title)) - 3) + f"╮{RESET}"
    bot = f"{C_BORDER}╰" + "─" * inner_w + f"╯{RESET}"
    body = [f"{C_BORDER}│{RESET} " + pad_ansi(r, inner_w - 2) + f" {C_BORDER}│{RESET}" for r in rows]
    return [top] + body + [bot]


def main():
    parser = argparse.ArgumentParser(description="Fullscreen TUI monitor for parallel XiangShan DiffTests")
    parser.add_argument("--log-dir", default="/content/DCIE2026/tests/results/finals_run")
    parser.add_argument("--interval", type=float, default=1.5)
    args = parser.parse_args()

    start = time.time()
    prev_cpu = None
    spin = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    tick = 0
    last_size = (0, 0)

    sys.stdout.write(ALT_ENTER + HIDE_CURSOR)
    sys.stdout.flush()
    try:
        while True:
            ts = shutil.get_terminal_size((120, 34))
            cols, lines_h = ts.columns, ts.lines
            inner_w = max(64, cols - 2)
            bar_w = max(18, inner_w - 30)

            cpu_tot, cores, prev_cpu = read_cpu_all(prev_cpu)
            mem_used, mem_tot = read_mem()
            mem_pct = 100.0 * mem_used / max(0.01, mem_tot)
            elapsed = time.time() - start

            logs = sorted(glob.glob(os.path.join(args.log_dir, "*_run.log")))
            # The threaded XiangShan binary is named emu_t4. Count both forms so
            # the TUI remains accurate for single-instance and parallel runs.
            emu_cnt = sum(
                int(subprocess.getoutput(f"pgrep -xc {name} 2>/dev/null").strip() or 0)
                for name in ("emu", "emu_t4")
            )
            stats = [inspect_log(p) for p in logs]
            passed = sum(1 for s in stats if s[1] == "PASS")
            failed = sum(1 for s in stats if s[1] == "FAIL")
            total = max(1, len(stats))
            done_pct = 100.0 * (passed + failed) / total if stats else 0.0

            sp = f"{C_CYAN}{spin[tick % len(spin)]}{RESET}" if emu_cnt > 0 else f"{C_GREEN}✔{RESET}"
            hdr = [
                f"{sp} {BOLD}{C_TEXT}DCIE2026 · Parallel XiangShan×NEMU DiffTest{RESET}   {C_SUB}Elapsed {BOLD}{C_YELLOW}{fmt_time(elapsed)}{RESET}   {C_SUB}Active emu {BOLD}{C_CYAN}{emu_cnt}{RESET}",
                f"{C_SUB}Suites{RESET}  {C_GREEN}{passed} PASS{RESET}  ·  {C_RED}{failed} FAIL{RESET}  ·  {C_SUB}{len(stats)} total{RESET}",
                f"{C_SUB}Done  {RESET}  {grad_bar(done_pct, bar_w, (137, 180, 250), (166, 227, 161))}",
            ]

            n_cols = 2 if (inner_w >= 84 and len(cores) >= 2) else 1
            col_w = (inner_w - 4 - (n_cols - 1) * 3) // n_cols
            core_bar_w = max(8, col_w - 13)
            c1, c2 = res_colors(cpu_tot)
            m1, m2 = res_colors(mem_pct)
            res_rows = [f"{C_SUB}CPU Total{RESET} {grad_bar(cpu_tot, max(16, bar_w - 4), c1, c2)}  {C_SUB}({len(cores)} cores){RESET}"]
            for i in range(0, len(cores), n_cols):
                cells = []
                for name, cp in cores[i:i + n_cols]:
                    cc1, cc2 = res_colors(cp)
                    cells.append(pad_ansi(f"{C_SUB}{name.upper():<4}{RESET} {grad_bar(cp, core_bar_w, cc1, cc2)}", col_w))
                res_rows.append("   ".join(cells))
            res_rows.append(f"{C_SUB}RAM      {RESET} {grad_bar(mem_pct, max(16, bar_w - 10), m1, m2)}  {C_SUB}({mem_used:4.1f}/{mem_tot:4.1f} GiB){RESET}")

            suite_rows = []
            if not stats:
                suite_rows.append(f"{C_SUB}(no *_run.log found in {args.log_dir} yet){RESET}")
            for name, status, col, hint, sz in stats:
                suite_rows.append(
                    f"{BOLD}{col}[{status}]{RESET} {BOLD}{C_TEXT}{name:<22}{RESET} {C_SUB}{sz/1024.0:6.1f} KB{RESET}  {C_TEXT}{hint[:max(16, inner_w - 44)]}{RESET}"
                )

            out = []
            out.extend(draw_box("DIFFTEST PROGRESS", hdr, inner_w))
            out.extend(draw_box("CPU PER-CORE & MEMORY", res_rows, inner_w))
            out.extend(draw_box("SIMULATION SUITES", suite_rows, inner_w))
            out.append(f" {DIM}{C_SUB}Ctrl+C to exit monitor (simulations keep running)  ·  log dir: {args.log_dir}{RESET}")

            prefix = CLEAR_HOME if (cols, lines_h) != last_size else HOME
            last_size = (cols, lines_h)
            sys.stdout.write(prefix + "\n".join(l + CLR_EOL for l in out[:lines_h]))
            sys.stdout.flush()

            if stats and emu_cnt == 0:
                time.sleep(2.0)
                break
            tick += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(SHOW_CURSOR + ALT_EXIT)
        sys.stdout.flush()


if __name__ == "__main__":
    main()

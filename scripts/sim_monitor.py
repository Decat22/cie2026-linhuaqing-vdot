#!/usr/bin/env python3
"""
DCIE2026 — Fullscreen Modern TrueColor TUI Monitor for Parallel XiangShan x NEMU DiffTests.
Zero external dependencies (Python 3 stdlib only). Shows per-core CPU bars, RAM/Disk,
and live status/result cards for every running simulation log.
"""

import argparse
from functools import lru_cache
import json
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import time

from check_finals import DOUBLE_TRAP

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


def format_cpu_set(cpus):
    cpus = sorted(cpus)
    if not cpus:
        return "-"
    groups = []
    start = prev = cpus[0]
    for cpu in cpus[1:]:
        if cpu == prev + 1:
            prev = cpu
            continue
        groups.append(str(start) if start == prev else f"{start}-{prev}")
        start = prev = cpu
    groups.append(str(start) if start == prev else f"{start}-{prev}")
    return ",".join(groups)


def thread_affinity(pid):
    """Check worker masks as well as the leader, including after a hot migration."""
    masks = {format_cpu_set(os.sched_getaffinity(int(pid)))}
    for task in (Path("/proc") / pid / "task").glob("[0-9]*"):
        if task.name == pid:
            continue
        try:
            masks.add(format_cpu_set(os.sched_getaffinity(int(task.name))))
        except ProcessLookupError:
            continue
    return masks.pop() if len(masks) == 1 else "MIXED " + "/".join(sorted(masks))


def emu_snapshot():
    """Collect PIDs and affinity masks from the same process snapshot."""
    processes = {}
    try:
        proc_rows = subprocess.check_output(
            ["ps", "-C", "emu,emu_t4", "-o", "pid=,comm="], text=True, stderr=subprocess.DEVNULL
        ).splitlines()
    except (OSError, subprocess.SubprocessError):
        return {}
    for row in proc_rows:
        parts = row.split(None, 1)
        if len(parts) != 2 or parts[1] not in ("emu", "emu_t4"):
            continue
        try:
            mask = thread_affinity(parts[0])
        except (OSError, ValueError):
            continue
        processes[parts[0]] = (parts[1], mask)
    return processes


def job_details(path, processes, now):
    """Label a running log from the same PID snapshot as the header."""
    pidfile = path.with_suffix(".pid")
    try:
        pid = pidfile.read_text().strip()
        exe, mask = processes[pid]
        elapsed = fmt_time(now - pidfile.stat().st_mtime)
    except (FileNotFoundError, KeyError):
        return ""
    group = {"0-3": "P", "4-7": "E", "8-11": "E"}.get(mask, "?")
    if exe == "emu" and mask.isdecimal() and int(mask) < 14:
        group = "P" if int(mask) < 4 else "E"
    return f"{group} {mask}  pid={pid}  {elapsed}"


def suite_paths(directory):
    root = Path(directory)
    manifest = root / "batch.jobs"
    if manifest.exists():
        return [root / (job + ".log") for job in manifest.read_text().splitlines()]
    return sorted(p for p in root.glob("*.log") if p.name.endswith("_run.log") or
                  p.stem in ("scalar", "rvv", "vdot", "vdotacc") or
                  p.with_suffix(".pid").exists() or p.with_suffix(".exit").exists())


def live_directories(log_dir):
    """Explicit log paths stay scoped to one batch, even if names are reused."""
    current = log_dir.resolve()
    if log_dir.name == "sim-current":
        try:
            index = log_dir.parent / ".sim-pool" / "active.json"
            paths = [Path(p) for p in json.loads(index.read_text())]
            if current in paths:
                return paths
        except (FileNotFoundError, ValueError):
            pass
    return [current]


def batch_name(directory):
    return directory.parent.name if directory.name == "batch" else directory.name


def latest_event(directories):
    logs = [path / "batch.events" for path in directories if (path / "batch.events").exists()]
    if not logs:
        return ""
    recent = max(logs, key=lambda log: log.stat().st_mtime_ns)
    entries = recent.read_text().splitlines()
    if not entries:
        return "waiting for slots"
    label = batch_name(recent.parent) + "  " if len(directories) > 1 else ""
    last_move = next((s for s in reversed(entries) if " MOVE " in s), "")
    suffix = "  ·  " + last_move if last_move and entries[-1] != last_move else ""
    return label + entries[-1] + suffix


def batch_times(directory, now, start):
    manifest = directory / "batch.jobs"
    if not manifest.exists():
        return "Elapsed " + fmt_time(now - start)
    submitted = manifest.stat().st_mtime
    end = directory / "batch.exit"
    finish = end.stat().st_mtime if end.exists() else now
    marker = directory / "batch.started"
    if marker.exists():
        first = marker.stat().st_mtime
    else:
        # Support batches submitted before the start marker was introduced.
        first = min((p.stat().st_mtime for p in directory.glob("*.pid")
                     if p.name != "batch.pid"), default=finish)
    return f"Run {fmt_time(finish - first)}  Queue {fmt_time(first - submitted)}"


def visible_suites(rows, stats, limit):
    """Keep active jobs and failures visible even on short terminals."""
    if len(rows) <= limit:
        return rows
    priority = {"RUN ": 0, "FAIL": 1, "WAIT": 2, "PASS": 3}
    indices = sorted(range(len(stats)), key=lambda i: priority[stats[i][1]])
    running = sum(s[1] == "RUN " for s in stats)
    shown = limit if running >= limit or limit == 1 else limit - 1
    result = [rows[i] for i in indices[:shown]]
    if shown < limit:
        result.append(f"{C_SUB}… {len(rows)-shown} more  ·  --once shows all jobs{RESET}")
    return result


def fit_line(line, width):
    """Truncate on visible characters without emitting partial escape sequences."""
    plain = strip_ansi(line)
    if len(plain) <= width:
        return line
    return plain[:max(0, width - 1)] + "…"


def compact_view(cols, height, title, stats, logs, processes, now, resources, event):
    """Spend the available lines on live workers before history and resource bars."""
    rows = []
    for path, (name, status, color, hint, _) in zip(logs, stats):
        if status == "RUN ":
            detail = job_details(path, processes, now)
            if detail:
                group, pid, elapsed = detail.rsplit(None, 2)
                hint = f"{group:<7} {elapsed}  {name}  {pid}  {hint}"
            else:
                hint = f"{name}  {hint}"
        else:
            hint = f"{name}  {hint}"
        rows.append(f"{color}{status}{RESET} {hint}")
    limit = max(0, height - 1)
    lines = [title]
    if limit:
        running = sum(s[1] == "RUN " for s in stats)
        extra = min(2, max(0, limit - max(1, running)))
        lines.extend(visible_suites(rows, stats, limit - extra))
        if extra:
            lines.append(resources)
        if extra == 2 and event:
            lines.append(event)
    return [fit_line(line, cols) for line in lines]


def inspect_log(path: str):
    path = Path(path)
    name = path.stem.removesuffix("_run")
    try:
        info = path.stat()
    except FileNotFoundError:
        if path.with_suffix(".exit").exists():
            return name, "FAIL", C_RED, "no simulation log", 0
        return name, "WAIT", C_SUB, "queued", 0
    status = path.with_suffix(".exit")
    rc = status.read_text().strip() if status.exists() else None
    verdict = path.with_suffix(".verdict")
    checked = verdict.read_text().strip() if verdict.exists() else None
    return log_summary(path, name, info.st_size, info.st_mtime_ns, rc, checked)


@lru_cache(maxsize=128)
def log_summary(path, name, size, mtime, rc, checked):
    # Finished PERF dumps can be several MiB. Cache only their compact summaries.
    txt = strip_ansi(path.read_text(errors="replace"))
    if DOUBLE_TRAP.search(txt):
        return name, "FAIL", C_RED, "trap at pc=0xe before AM exit", size
    if rc not in (None, "0"):
        return name, "FAIL", C_RED, f"exit={rc}", size
    lines = [l.strip() for l in txt.splitlines() if l.strip()]
    last = lines[-1] if lines else "running..."

    failure = re.search(r"(different at pc|ABORT|HIT BAD TRAP|[A-Z_]+_FAIL|EXCEEDING CYCLE/INSTR LIMIT)[^\n]*", txt)
    if failure:
        return name, "FAIL", C_RED, failure.group(0)[:48], size
    if checked is not None and checked != "PASS":
        return name, "FAIL", C_RED, "validation failed", size
    if "HIT GOOD TRAP" in txt:
        m = re.search(r"cycleCnt\s*=\s*(\d+(?:,\d{3})*)", txt)
        cyc = f"cycles={m.group(1)}" if m else "good"
        m2 = re.search(r"TOTAL_CASES=(\d+).*?PASSED_CASES=(\d+)", txt, re.S)
        if m2:
            cyc += f"  {m2.group(2)}/{m2.group(1)}"
        model = re.search(r"^MODEL_PASS [0-3] (\d+) (\d+)$", txt, re.M)
        if model:
            cyc = f"model={model[1]} instret={model[2]}"
        if not (path.parent / "batch.jobs").exists() or (rc == "0" and checked == "PASS"):
            return name, "PASS", C_GREEN, cyc, size
        return name, "RUN ", C_CYAN, "validating", size
    if rc is not None:
        return name, "FAIL", C_RED, "missing good trap", size
    m_t = re.findall(r"\[time=\s*(\d+)\]", txt)
    hint = f"time={m_t[-1]}" if m_t else last[:44]
    if hint.startswith("[WARNING]"):
        hint = "starting"
    return name, "RUN ", C_CYAN, hint, size


def draw_box(title: str, rows, inner_w: int) -> list:
    top = f"{C_BORDER}╭─ {BOLD}{C_BLUE}{title}{RESET}{C_BORDER} " + "─" * max(0, inner_w - len(strip_ansi(title)) - 3) + f"╮{RESET}"
    bot = f"{C_BORDER}╰" + "─" * inner_w + f"╯{RESET}"
    def cell(row):
        width = inner_w - 2
        return pad_ansi(fit_line(row, width), width)
    body = [f"{C_BORDER}│{RESET} " + cell(r) + f" {C_BORDER}│{RESET}" for r in rows]
    return [top] + body + [bot]


def main():
    parser = argparse.ArgumentParser(description="Fullscreen TUI monitor for parallel XiangShan DiffTests")
    parser.add_argument("--log-dir", default=Path(__file__).resolve().parents[1] / "tests/results/finals_run", type=Path)
    parser.add_argument("--interval", type=float, default=1.5)
    parser.add_argument("--once", action="store_true", help="print a plain-text snapshot")
    parser.add_argument("--follow", action="store_true", help="stay open between batches")
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("interval must be positive")
    args.once = args.once or not sys.stdout.isatty()

    start = time.time()
    _, _, prev_cpu = read_cpu_all(None)
    time.sleep(0.15)
    spin = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    tick = 0
    last_size = (0, 0)

    if not args.once:
        sys.stdout.write(ALT_ENTER + HIDE_CURSOR)
        sys.stdout.flush()
    try:
        while True:
            ts = shutil.get_terminal_size((120, 34))
            cols, lines_h = ts.columns, ts.lines
            inner_w = max(36, cols - 2)
            bar_w = max(18, inner_w - 30)

            cpu_tot, cores, prev_cpu = read_cpu_all(prev_cpu)
            mem_used, mem_tot = read_mem()
            mem_pct = 100.0 * mem_used / max(0.01, mem_tot)
            now = time.time()
            directories = live_directories(args.log_dir)
            directory = directories[0]
            timing = batch_times(directory, now, start)
            logs = [p for d in directories for p in suite_paths(d)]
            processes = emu_snapshot()
            emu_cnt = len(processes)
            affinity = ", ".join(f"{exe}[{pid}] {mask}" for pid, (exe, mask) in processes.items()) or "none"
            stats = [inspect_log(p) for p in logs]
            if len(directories) > 1:
                stats = [(f"{s[0]}@{batch_name(p.parent)}", *s[1:]) for p, s in zip(logs, stats)]
            passed = sum(1 for s in stats if s[1] == "PASS")
            failed = sum(1 for s in stats if s[1] == "FAIL")
            total = max(1, len(stats))
            done_pct = 100.0 * (passed + failed) / total if stats else 0.0

            sp = f"{C_CYAN}{spin[tick % len(spin)]}{RESET}" if emu_cnt > 0 else f"{C_GREEN}✔{RESET}"
            hdr = [
                f"{sp} {BOLD}{C_TEXT}DCIE2026 · XiangShan×NEMU DiffTest{RESET}   {BOLD}{C_YELLOW}{timing}{RESET}",
                f"{C_SUB}Suites{RESET}  {C_GREEN}{passed} PASS{RESET}  ·  {C_RED}{failed} FAIL{RESET}  ·  {C_SUB}{len(stats)} total{RESET}",
                f"{C_SUB}Active {emu_cnt}  {RESET}{BOLD}{C_YELLOW}{affinity}{RESET}",
                f"{C_SUB}Done  {RESET}  {grad_bar(done_pct, bar_w, (137, 180, 250), (166, 227, 161))}",
            ]
            label = batch_name(directory)
            if len(directories) > 1:
                label = f"{len(directories)} batches  ·  oldest {label}"
            latest = latest_event(directories)
            if latest:
                hdr[1] += f"  ·  {label}"
                hdr.append(f"{C_SUB}Latest   {RESET}{latest}")

            n_cols = min(4, max(1, inner_w // 32))
            col_w = (inner_w - 4 - (n_cols - 1) * 3) // n_cols
            core_bar_w = max(8, col_w - 13)
            c1, c2 = res_colors(cpu_tot)
            m1, m2 = res_colors(mem_pct)
            res_rows = [f"{C_SUB}CPU Total{RESET} {grad_bar(cpu_tot, max(8, bar_w - 4), c1, c2)}  {C_SUB}({len(cores)} cores){RESET}"]
            # Give every running worker a row before spending space on CPU bars.
            workers = sum(s[1] == "RUN " for s in stats)
            reserve = min(max(4, workers + 1), max(1, len(stats)))
            core_rows = len(cores) if args.once else max(0, lines_h - 9 - len(hdr) - reserve)
            for i in range(0, min(len(cores), n_cols * core_rows), n_cols):
                cells = []
                for name, cp in cores[i:i + n_cols]:
                    cc1, cc2 = res_colors(cp)
                    cells.append(pad_ansi(f"{C_SUB}{name.upper():<4}{RESET} {grad_bar(cp, core_bar_w, cc1, cc2)}", col_w))
                res_rows.append("   ".join(cells))
            res_rows.append(f"{C_SUB}RAM      {RESET} {grad_bar(mem_pct, max(8, bar_w - 10), m1, m2)}  {C_SUB}({mem_used:4.1f}/{mem_tot:4.1f} GiB){RESET}")

            suite_rows = []
            if not stats:
                suite_rows.append(f"{C_SUB}(no simulation logs in {args.log_dir}){RESET}")
            for path, (name, status, col, hint, sz) in zip(logs, stats):
                if status == "RUN ":
                    detail = job_details(path, processes, now)
                    if detail:
                        hint = f"{detail}  {hint}"
                suite_rows.append(
                    f"{BOLD}{col}[{status}]{RESET} {BOLD}{C_TEXT}{name:<16}{RESET} {C_TEXT}{hint}{RESET}  {C_SUB}{sz/1024.0:6.1f} KB{RESET}"
                )

            if not args.once:
                available = max(1, lines_h - 7 - len(hdr) - len(res_rows))
                suite_rows = visible_suites(suite_rows, stats, available)
            out = []
            out.extend(draw_box("DIFFTEST PROGRESS", hdr, inner_w))
            out.extend(draw_box("CPU PER-CORE & MEMORY", res_rows, inner_w))
            out.extend(draw_box("SIMULATION SUITES", suite_rows, inner_w))
            out.append(f" {DIM}{C_SUB}Ctrl+C closes this view  ·  {str(args.log_dir)[:max(0, cols - 31)]}{RESET}")

            if args.once:
                print(strip_ansi("\n".join(out[:-1])))
                break
            if lines_h < 18 or cols < 70:
                title = f"{passed}/{len(stats)} PASS  {failed} FAIL  {label}  {timing}"
                resources = f"CPU {cpu_tot:.0f}%  RAM {mem_used:.1f}/{mem_tot:.1f} GiB  Ctrl+C closes"
                out = compact_view(cols, lines_h, title, stats, logs, processes, now, resources, latest)
            prefix = CLEAR_HOME if (cols, lines_h) != last_size else HOME
            last_size = (cols, lines_h)
            sys.stdout.write(prefix + "\n".join(fit_line(l, cols) + CLR_EOL for l in out[:lines_h]) + "\033[J")
            sys.stdout.flush()

            if not args.follow and stats and emu_cnt == 0 and passed + failed == len(stats):
                time.sleep(2.0)
                break
            tick += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        if not args.once:
            sys.stdout.write(SHOW_CURSOR + ALT_EXIT)
            sys.stdout.flush()


if __name__ == "__main__":
    main()

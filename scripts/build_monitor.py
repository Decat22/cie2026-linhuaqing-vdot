#!/usr/bin/env python3
"""
DCIE2026 — Fullscreen Modern TrueColor TUI Monitor for XiangShan `emu` Build.
Zero external dependencies (Python 3 stdlib only). Adapts to full terminal size
with per-core CPU bars, stage pipeline, ETA, memory/disk telemetry & live logs.
"""

import argparse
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
C_MAUVE = fg(203, 166, 247)
C_TRACK = fg(69, 71, 90)


def strip_ansi(s: str) -> str:
    return re.sub(r"\033\[[0-9;]*m", "", s)


def pad_ansi(s: str, width: int) -> str:
    vis = len(strip_ansi(s))
    if vis >= width:
        return s
    return s + " " * (width - vis)


def fmt_time(sec: float) -> str:
    sec = max(0, int(sec))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def grad_bar(pct: float, width: int = 30, c_start=(137, 180, 250), c_end=(166, 227, 161)) -> str:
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
    used = tot - info["MemAvailable"]
    return used, tot


def read_tail(path: str, n: int):
    if not os.path.exists(path):
        return [f"(waiting for {path}...)"]
    with open(path, errors="replace") as f:
        lines = f.read().splitlines()
    return lines[-n:] if lines else ["(log is empty)"]


def color_log(line: str, max_len: int) -> str:
    txt = line[:max_len]
    low = txt.lower()
    if any(k in low for k in ("error", "fatal", "exception", "failed")):
        return f"{C_RED}{txt}{RESET}"
    if "warn" in low:
        return f"{C_YELLOW}{txt}{RESET}"
    if any(k in low for k in ("done", "finished", "ready", "emu_build_exit_code=0")):
        return f"{C_GREEN}{txt}{RESET}"
    if any(k in low for k in ("[768/768]", "runmain", "firtool", "verilator", "linking")):
        return f"{C_CYAN}{txt}{RESET}"
    return f"{C_SUB}{txt}{RESET}"


def dir_stats(path: str):
    if not os.path.isdir(path):
        return 0, 0, 0, 0.0
    cpp = o = other = 0
    total_bytes = 0
    for entry in os.scandir(path):
        if entry.is_file(follow_symlinks=False):
            n = entry.name
            if n.endswith(".cpp"):
                cpp += 1
            elif n.endswith(".o"):
                o += 1
            else:
                other += 1
            try:
                total_bytes += entry.stat(follow_symlinks=False).st_size
            except OSError:
                pass
    return cpp, o, other, total_bytes / (1024.0 * 1024.0)


def detect_stage(xs_home: str, log_lines, elapsed: float):
    emu_bin = os.path.join(xs_home, "build", "emu")
    rtl_sv = os.path.join(xs_home, "build", "rtl", "SimTop.sv")
    emu_obj = os.path.join(xs_home, "build", "emu-compile")
    gen_dir = os.path.join(xs_home, "build", "generated-src")
    joined = "\n".join(log_lines)

    if os.path.exists(emu_bin):
        mb = os.path.getsize(emu_bin) / (1024.0 * 1024.0)
        return 4, f"DONE · build/emu ready ({mb:.1f} MB)", 100.0, "00:00", C_GREEN

    ver_running = bool(subprocess.getoutput("pgrep -x verilator_bin 2>/dev/null").strip())
    cc_running = bool(subprocess.getoutput("pgrep -x cc1plus 2>/dev/null || pgrep -x g++ 2>/dev/null || pgrep -x ld 2>/dev/null").strip())
    cpp_c, o_c, oth_c, mb_c = dir_stats(emu_obj)
    if cpp_c == 0 and o_c == 0:
        g_cpp, g_o, g_oth, g_mb = dir_stats(gen_dir)
    else:
        g_cpp, g_o, g_oth, g_mb = cpp_c, o_c, oth_c, mb_c

    if (o_c > 0 or cc_running) and not ver_running:
        sub = min(1.0, o_c / max(1, cpp_c))
        pct = 70.0 + 28.0 * sub
        eta = fmt_time(elapsed * (100.0 - pct) / max(1.0, pct))
        return 4, f"C++ Build & Link ({o_c}/{cpp_c} .o · {mb_c:.0f} MB)", pct, eta, C_GREEN

    if ver_running or g_cpp > 0:
        files_n = g_cpp + g_o + g_oth
        pct = min(69.0, 50.0 + 19.0 * min(1.0, g_mb / 200.0))
        return 3, f"Verilator Codegen ({g_cpp} .cpp · {files_n} files · {g_mb:.1f} MB)", pct, "~03:00–08:00", C_CYAN

    if os.path.exists(rtl_sv):
        return 2, "SimTop.sv Ready → Launching Verilator", 48.0, "~08:00", C_CYAN

    if subprocess.getoutput("pgrep -fa firtool 2>/dev/null").strip():
        return 2, "firtool Lowering SystemVerilog", 40.0, "~03:00–06:00", C_MAUVE

    m_run = re.findall(r"xiangshan\.test\.runMain\s+(\d+)s", joined)
    if m_run:
        sec = int(m_run[-1])
        pct = min(38.0, 20.0 + 18.0 * sec / 600.0)
        return 2, f"Chisel Elaboration (runMain {sec}s)", pct, f"~{fmt_time(max(60, 600 - sec))} stage", C_BLUE

    m_mill = re.findall(r"\[(\d+)/(\d+)\]", joined)
    if m_mill:
        a, b = int(m_mill[-1][0]), int(m_mill[-1][1])
        return 1, f"Scala / Chisel Compile ({a}/{b})", 20.0 * a / max(1, b), "estimating", C_YELLOW

    return 1, "Initializing JVM / mill", 5.0, "estimating", C_YELLOW


def draw_box(title: str, rows, inner_w: int) -> list:
    top = f"{C_BORDER}╭─ {BOLD}{C_BLUE}{title}{RESET}{C_BORDER} " + "─" * max(0, inner_w - len(strip_ansi(title)) - 3) + f"╮{RESET}"
    bot = f"{C_BORDER}╰" + "─" * inner_w + f"╯{RESET}"
    body = [f"{C_BORDER}│{RESET} " + pad_ansi(r, inner_w - 2) + f" {C_BORDER}│{RESET}" for r in rows]
    return [top] + body + [bot]


def main():
    parser = argparse.ArgumentParser(description="Fullscreen TrueColor TUI monitor for XiangShan emu build")
    parser.add_argument("--log", default="/content/build_emu.log")
    parser.add_argument("--xs-home", default="/content/xs-env/XiangShan")
    parser.add_argument("--interval", type=float, default=1.2)
    args = parser.parse_args()

    start = os.path.getctime(args.log) if os.path.exists(args.log) else time.time()
    prev_cpu = None
    spin = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    tick = 0
    last_size = (0, 0)

    sys.stdout.write(ALT_ENTER + HIDE_CURSOR)
    sys.stdout.flush()
    try:
        while True:
            ts = shutil.get_terminal_size((120, 36))
            cols, lines_h = ts.columns, ts.lines
            inner_w = max(60, cols - 2)
            bar_w = max(18, inner_w - 30)

            cpu_tot, cores, prev_cpu = read_cpu_all(prev_cpu)
            mem_used, mem_tot = read_mem()
            mem_pct = 100.0 * mem_used / max(0.01, mem_tot)
            du = shutil.disk_usage("/content" if os.path.exists("/content") else "/")
            disk_used, disk_tot = du.used / 1e9, du.total / 1e9
            disk_pct = 100.0 * disk_used / max(0.01, disk_tot)
            elapsed = time.time() - start

            tail_all = read_tail(args.log, max(20, lines_h))
            step_idx, stage, pct, eta_s, stage_col = detect_stage(args.xs_home, tail_all, elapsed)
            sp = f"{C_CYAN}{spin[tick % len(spin)]}{RESET}" if pct < 100.0 else f"{C_GREEN}✔{RESET}"

            pills = []
            for idx, label in [(1, "1 Scala"), (2, "2 Chisel/SV"), (3, "3 Verilator Gen"), (4, "4 C++ Build")]:
                if idx < step_idx or pct >= 100.0:
                    pills.append(f"{C_GREEN}● {label}{RESET}")
                elif idx == step_idx:
                    pills.append(f"{BOLD}{C_CYAN}◉ {label}{RESET}")
                else:
                    pills.append(f"{DIM}{C_SUB}○ {label}{RESET}")

            build_rows = [
                f"{sp} {BOLD}{C_TEXT}DCIE2026 · XiangShan emu Build{RESET}   {C_SUB}Elapsed {BOLD}{C_YELLOW}{fmt_time(elapsed)}{RESET}   {C_SUB}ETA {BOLD}{C_GREEN}{eta_s}{RESET}   " + "  ".join(pills),
                f"{C_SUB}Stage{RESET}  {BOLD}{stage_col}{stage}{RESET}",
                f"{C_SUB}Total{RESET}  {grad_bar(pct, bar_w, (137, 180, 250), (166, 227, 161))}",
            ]

            # Per-core CPU grid (2 columns when wide, else 1)
            n_cols = 2 if (inner_w >= 84 and len(cores) >= 2) else 1
            col_w = (inner_w - 4 - (n_cols - 1) * 3) // n_cols
            core_bar_w = max(8, col_w - 13)
            core_rows = []
            c1, c2 = res_colors(cpu_tot)
            m1, m2 = res_colors(mem_pct)
            d1, d2 = res_colors(disk_pct)
            core_rows.append(f"{C_SUB}CPU Total{RESET} {grad_bar(cpu_tot, max(16, bar_w - 4), c1, c2)}  {C_SUB}({len(cores)} cores){RESET}")
            for i in range(0, len(cores), n_cols):
                cells = []
                for name, cp in cores[i:i + n_cols]:
                    cc1, cc2 = res_colors(cp)
                    label = f"{name.upper():<4}"
                    cells.append(pad_ansi(f"{C_SUB}{label}{RESET} {grad_bar(cp, core_bar_w, cc1, cc2)}", col_w))
                core_rows.append("   ".join(cells))
            core_rows.append(f"{C_SUB}RAM      {RESET} {grad_bar(mem_pct, max(16, bar_w - 10), m1, m2)}  {C_SUB}({mem_used:4.1f}/{mem_tot:4.1f} GiB){RESET}")
            core_rows.append(f"{C_SUB}Disk     {RESET} {grad_bar(disk_pct, max(16, bar_w - 10), d1, d2)}  {C_SUB}({disk_used:4.1f}/{disk_tot:4.1f} GB){RESET}")

            ps_out = subprocess.getoutput("ps -eo pid,pcpu,pmem,comm --sort=-%cpu | head -n 5").splitlines()
            ps_rows = [f"{C_SUB}{ps_out[0]}{RESET}"] if ps_out else []
            for line in ps_out[1:]:
                ps_rows.append(f"{C_TEXT}{line[:inner_w - 4]}{RESET}")

            out = []
            out.extend(draw_box("BUILD PROGRESS", build_rows, inner_w))
            out.extend(draw_box("CPU PER-CORE & MEMORY TELEMETRY", core_rows, inner_w))
            out.extend(draw_box("TOP PROCESSES", ps_rows, inner_w))

            # Fill remaining vertical height with live logs
            used_h = len(out) + 3  # 2 for log box border + 1 footer
            log_n = max(3, lines_h - used_h)
            log_lines = tail_all[-log_n:]
            while len(log_lines) < log_n:
                log_lines.insert(0, "")
            log_rows = [color_log(l, inner_w - 4) for l in log_lines]
            out.extend(draw_box("RECENT LOGS", log_rows, inner_w))
            out.append(f" {DIM}{C_SUB}Ctrl+C to exit (build keeps running)  ·  {cols}×{lines_h}  ·  log: {args.log}{RESET}")

            prefix = CLEAR_HOME if (cols, lines_h) != last_size else HOME
            last_size = (cols, lines_h)
            sys.stdout.write(prefix + "\n".join(line + CLR_EOL for line in out[:lines_h]))
            sys.stdout.flush()

            if pct >= 100.0:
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

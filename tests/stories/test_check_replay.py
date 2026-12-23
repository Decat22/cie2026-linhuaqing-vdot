import unittest

from check_replay import check, measurements


class ReplayMarkers(unittest.TestCase):
    def test_all_six_counters_between_start_and_verdict(self):
        rows = [f"REPLAY_BENCH_{name}_{metric}=123"
                for name in ("RVV_WIDE", "VDOTACC_8", "VDOT16ACC")
                for metric in ("CYCLES", "INSTRET")]
        log = "\r\n".join(["Difftest enabled", *rows, "STORIES_PROJECTIONS_PASS 36",
                           "HIT GOOD TRAP"])
        self.assertEqual(measurements(log), {row.split("=")[0]: 123 for row in rows})
        for line in rows:
            for replacement in ("", line + "\n" + line, line[:-3] + "0", line[:-3] + "-1",
                                line + "x", line.replace("BENCH_", "BENCH_UNKNOWN_")):
                with self.assertRaises(ValueError):
                    measurements(log.replace(line, replacement))
        missing = log.replace(rows[0], "")
        for bad in (missing + "\n" + rows[0], rows[0] + "\n" + missing):
            with self.assertRaises(ValueError):
                measurements(bad)

    def test_complete(self):
        lines = ["Core 0. Difftest enabled.", "STORIES_PROJECTIONS_PASS 36",
                 "Core 0: HIT GOOD TRAP at pc = 0x80000560"]
        log = "\r\n".join(lines)
        check(log, "0\n")
        check(log.replace(lines[1], "REPLAY_BENCH_VDOT16ACC_CYCLES=100\n" + lines[1]), "0")
        for bad in (log + "\n" + log, log.replace("36", "35"), "\n".join(reversed(lines)),
                    log + "\nSTORIES_FAIL", log + "\ndifferent at pc", log + "\nABORT",
                    log.replace(lines[1], ""), log.replace(lines[0], ""), log.replace(lines[2], "")):
            with self.assertRaises(ValueError):
                check(bad, "0")
        for status in ("", "137", "0\n0"):
            with self.assertRaises(ValueError):
                check(log, status)

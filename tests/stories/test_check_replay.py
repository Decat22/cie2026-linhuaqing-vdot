import unittest

from check_replay import check


class ReplayMarkers(unittest.TestCase):
    def test_complete(self):
        lines = ["Core 0. Difftest enabled.", "STORIES_PROJECTIONS_PASS 36",
                 "Core 0: HIT GOOD TRAP at pc = 0x80000560"]
        log = "\r\n".join(lines)
        check(log, "0\n")
        for bad in (log + "\n" + log, log.replace("36", "35"), "\n".join(reversed(lines)),
                    log + "\nSTORIES_FAIL", log + "\ndifferent at pc", log + "\nABORT",
                    log.replace(lines[1], ""), log.replace(lines[0], ""), log.replace(lines[2], "")):
            with self.assertRaises(ValueError):
                check(bad, "0")
        for status in ("", "137", "0\n0"):
            with self.assertRaises(ValueError):
                check(log, status)

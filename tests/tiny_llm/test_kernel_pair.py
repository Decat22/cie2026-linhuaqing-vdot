import unittest
from check_kernel_pair import compare


class PairTests(unittest.TestCase):
    def test_two_accumulator_widths(self):
        from check_kernel_pair import samples, recurrence
        rows = [f"{tag} {i} 80 {n}" for i in range(8)
                for tag, n in (("ACC_CHAIN", 144), ("ACC_CHAIN16", 176))]
        log = "\r\n".join(["Difftest enabled", *rows, "ACC_CHAIN16_PASS", "ACC_CHAIN_PASS",
                           "HIT GOOD TRAP"])
        result = samples(log, "0", "ACC_CHAIN")
        self.assertEqual(recurrence(result["ACC_CHAIN"]), 2)
        self.assertEqual(recurrence(result["ACC_CHAIN16"]), 3)
        for bad in (log.replace(rows[1], ""), log.replace(rows[1], rows[3]),
                    log.replace("ACC_CHAIN16_PASS", ""), log + "\nPAIR 64 0 3 4"):
            with self.assertRaises(ValueError):
                samples(bad, "0", "ACC_CHAIN")

    def test_compare(self):
        for tag in ("SUM_PAIR", "PAIR", "PANEL"):
            prefixes = ["PAIR 64", "PAIR 128"] if tag == "PAIR" else [tag]
            if tag == "PANEL":
                prefixes = ["PANEL 16", "PANEL 8"]
            rows = [f"{p} {i} {100+i} 50" for p in prefixes for i in range(8)]
            log = "\r\n".join(["Difftest enabled.", *rows, tag+"_PASS", "HIT GOOD TRAP"])
            expected = {64: (828, 400)}
            if tag == "PAIR":
                expected[128] = (828, 400)
            if tag == "PANEL":
                expected = {16: (828, 400), 8: (828, 400)}
            self.assertEqual(compare(log, "0\n", tag), expected)
            for bad in (log+log, log+" FAIL", log.replace(rows[0], rows[1]),
                        log.replace(rows[-1], ""), log.replace(" 50", " 0"),
                        log.replace("Difftest enabled", ""), log.replace("_PASS", ""),
                        log.replace("HIT GOOD TRAP", ""), log.replace(" 100 ", " -1 ")):
                with self.assertRaises(ValueError):
                    compare(bad, "0", tag)
            with self.assertRaises(ValueError):
                compare(log, "1", tag)

    def test_variable_work(self):
        from check_kernel_pair import samples, recurrence
        for tag, start, passed in (("RVV_QK", 1, "SCORES_PASS"),
                                   ("ACC_CHAIN", 0, "ACC_CHAIN_PASS")):
            rows = [f"{tag} {i+start} 80 {144+i}" for i in range(8)]
            log = "\n".join(["Difftest enabled", *rows, passed, "HIT GOOD TRAP"])
            pairs = samples(log, "0", tag)[tag]
            self.assertEqual(pairs[-1], (80, 151))
            if tag == "ACC_CHAIN":
                self.assertEqual(recurrence(pairs), 67.5/32)
            for bad in (log.replace(rows[0], rows[1]), log.replace(passed, ""),
                        log + "\nPAIR 64 0 3 4", log.replace(" 80 ", " 0 "),
                        log + log, log.replace(rows[-1], ""), log + " FAIL"):
                with self.assertRaises(ValueError):
                    samples(bad, "0", tag)
            with self.assertRaises(ValueError):
                samples(log, "1", tag)

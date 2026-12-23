import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import estimate_power as power


class PowerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_only_input_data_and_clock(self):
        path = self.root / "test.lib"
        path.write_text('''
        library(test) {
          capacitive_load_unit(1,ff);
          leakage_power_unit : "1nW";
          cell ("DFF_X1") { area: 4.5; cell_leakage_power: 80;
            pin(D) { direction : input;
              internal_power() { values("}"); }
              max_capacitance : 37.9; fall_capacitance : 3;
              capacitance : 1e+0; rise_capacitance : 4.5; }
            pin(CK) { direction : input; clock : true; capacitance: 2; }
            pin(Q) { direction : output; capacitance: 42; max_capacitance : 20; }
          }
          cell (AND2_X1) {
            pin (A) { direction: input; capacitance: 1; }
            pin (B) { direction: input; capacitance: 3; }
          }
        }''')
        lib = power.parse_liberty(path)
        self.assertEqual(lib["DFF_X1"]["cin_ff"], 1)
        self.assertEqual(lib["AND2_X1"]["cin_ff"], 2)
        result = power.analyze_module("test", {"DFF_X1": 2}, lib)
        self.assertAlmostEqual(result["clock_mw"], 4 * 1.21e-3)
        self.assertAlmostEqual(result["data_mw"], .25 * 6 * 1.21e-3)
        self.assertAlmostEqual(result["leak_uw"], .16)
        for alpha, value in zip((.20, .35), result["total_range_mw"]):
            self.assertAlmostEqual(value, (alpha*6 + 4)*1.21e-3 + .00016)

    def test_last_stat_and_incomplete_log(self):
        log = self.root / "stat.log"
        log.write_text("  1 8.9 cells\n  1 8.9 DFF\n  2 1.55E+04 cells\n  2 1.55E+04 FA_X1\n")
        self.assertEqual(power.parse_yosys_cells(log), {"FA_X1": 2})
        log.write_text("  2 1.0 cells\n  1 1.0 HA_X1\n")
        with self.assertRaises(ValueError):
            power.parse_yosys_cells(log)

    def test_missing_unified_log(self):
        for name in power.TARGETS[:-1]:
            (self.root/(name + "_lib.log")).write_text("  1 1 cells\n  1 1 INV_X1\n")
        with patch.object(sys, "argv", ["power", "--synth-dir", str(self.root)]):
            with self.assertRaisesRegex(FileNotFoundError, "vdot16_acc_csa_pipe2_lib.log"):
                power.main()

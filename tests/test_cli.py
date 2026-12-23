import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from bond_calc.cli import main


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


BOND = ["--coupon", "5", "--freq", "1",
        "--settlement", "2026-01-01", "--maturity", "2036-01-01"]


class TestCli(unittest.TestCase):
    def test_price_par(self):
        code, out, _ = run(["price", *BOND, "--yield", "5"])
        self.assertEqual(code, 0)
        self.assertIn("Clean price       : 1,000.00", out)

    def test_price_discount_textbook(self):
        code, out, _ = run(["price", *BOND, "--yield", "6"])
        self.assertEqual(code, 0)
        self.assertIn("926.40", out)
        self.assertIn("Current yield     : 5.3972%", out)

    def test_ytm(self):
        code, out, _ = run(["ytm", *BOND, "--price", "926.40"])
        self.assertEqual(code, 0)
        self.assertIn("Yield to maturity : 6.0000%", out)

    def test_analyze_with_shift(self):
        code, out, _ = run(["analyze", *BOND, "--yield", "6",
                            "--shift-bp", "100"])
        self.assertEqual(code, 0)
        self.assertIn("Macaulay duration : 8.0225 years", out)
        self.assertIn("DV01 / PV01", out)
        self.assertIn("exact change", out)

    def test_duration_alias(self):
        code, out, _ = run(["duration", *BOND, "--yield", "6"])
        self.assertEqual(code, 0)
        self.assertIn("Modified duration : 7.5684", out)

    def test_schedule(self):
        code, out, _ = run(["schedule", "--coupon", "5", "--freq", "2",
                            "--settlement", "2026-04-15",
                            "--maturity", "2028-01-15"])
        self.assertEqual(code, 0)
        self.assertIn("Accrued interest  : 12.50", out)
        self.assertIn("2028-01-15", out)
        self.assertIn("1,025.00", out)

    def test_curve(self):
        code, out, _ = run(["curve", "--par-yields", "2,2.5,3,3.2,3.5",
                            "--interpolate", "2.5", "--nelson-siegel"])
        self.assertEqual(code, 0)
        self.assertIn("2.5063%", out)       # 2y spot
        self.assertIn("3.0151%", out)       # 1y forward starting year 1
        self.assertIn("2.7633%", out)       # interpolated 2.5y spot
        self.assertIn("Nelson-Siegel fit", out)

    def test_compare_default_and_custom(self):
        code, out, _ = run(["compare"])
        self.assertEqual(code, 0)
        self.assertIn("926.40", out)
        code, out, _ = run(["compare", "--bond", "5,5,10,1",
                            "--bond", "0,4,10,1"])
        self.assertEqual(code, 0)
        self.assertIn("1,000.00", out)
        self.assertIn("675.56", out)

    def test_invalid_maturity_is_clean_error(self):
        code, _, err = run(["price", "--coupon", "5", "--yield", "5",
                            "--settlement", "2026-01-01",
                            "--maturity", "2025-01-01"])
        self.assertEqual(code, 2)
        self.assertIn("maturity", err)

    def test_invalid_curve_input_is_clean_error(self):
        code, _, err = run(["curve", "--par-yields", "abc"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)


if __name__ == "__main__":
    unittest.main()

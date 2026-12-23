import unittest
from datetime import date

from bond_calc.daycount import (
    actual_days,
    normalise_day_count,
    thirty_360_us_days,
    year_fraction_30_360,
)


class TestThirty360(unittest.TestCase):
    def test_half_year_is_180(self):
        self.assertEqual(
            thirty_360_us_days(date(2026, 1, 15), date(2026, 7, 15)), 180)

    def test_quarter_is_90(self):
        self.assertEqual(
            thirty_360_us_days(date(2026, 1, 15), date(2026, 4, 15)), 90)

    def test_full_year_is_360(self):
        self.assertEqual(
            thirty_360_us_days(date(2026, 3, 10), date(2027, 3, 10)), 360)
        self.assertEqual(
            year_fraction_30_360(date(2026, 3, 10), date(2027, 3, 10)), 1.0)

    def test_day_31_capped_when_start_is_30(self):
        # US rule: D1=30 -> D2 capped at 30, so 30 Jan -> 31 Mar = 60 days.
        self.assertEqual(
            thirty_360_us_days(date(2026, 1, 30), date(2026, 3, 31)), 60)

    def test_day_31_kept_when_start_below_30(self):
        # D1=15 (<30) -> D2=31 kept: 15 Jan -> 31 Jan = 16 days.
        self.assertEqual(
            thirty_360_us_days(date(2026, 1, 15), date(2026, 1, 31)), 16)

    def test_february_end_treated_as_30(self):
        # 28 Feb 2026 (last day) -> 28 Aug: start counts as 30,
        # days = 30*6 + (28-30) = 178.
        self.assertEqual(
            thirty_360_us_days(date(2026, 2, 28), date(2026, 8, 28)), 178)


class TestActualAndNormalise(unittest.TestCase):
    def test_actual_days(self):
        self.assertEqual(actual_days(date(2026, 1, 15), date(2026, 4, 15)), 90)
        self.assertEqual(actual_days(date(2026, 1, 15), date(2026, 7, 15)), 181)
        self.assertEqual(actual_days(date(2024, 2, 1), date(2024, 3, 1)), 29)

    def test_normalise_aliases(self):
        self.assertEqual(normalise_day_count("30/360"), "30/360")
        self.assertEqual(normalise_day_count("ACT/ACT"), "actual/actual")
        self.assertEqual(normalise_day_count(" icma "), "actual/actual")

    def test_normalise_rejects_unknown(self):
        with self.assertRaises(ValueError):
            normalise_day_count("actual/365")


if __name__ == "__main__":
    unittest.main()

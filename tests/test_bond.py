import unittest
from datetime import date

from bond_calc.bond import (
    Bond,
    add_months,
    zero_coupon_duration,
    zero_coupon_price,
    zero_coupon_yield,
)


def bond(**kw):
    defaults = dict(face=1000.0, coupon_rate=0.05, freq=1,
                    settlement=date(2026, 1, 1), maturity=date(2036, 1, 1))
    defaults.update(kw)
    return Bond(**defaults)


class TestPricing(unittest.TestCase):
    def test_par_bond_prices_at_face(self):
        # Textbook: coupon == yield -> price == face.
        self.assertAlmostEqual(bond().clean_price(0.05), 1000.0, places=9)

    def test_discount_bond_textbook_value(self):
        # 10y 5% annual, yield 6%: 50*a-angle-10@6% + 1000/1.06^10
        expected = 50 * (1 - 1.06 ** -10) / 0.06 + 1000 / 1.06 ** 10
        self.assertAlmostEqual(expected, 926.40, places=2)
        self.assertAlmostEqual(bond().clean_price(0.06), expected, places=9)

    def test_premium_bond_above_par(self):
        self.assertGreater(bond().clean_price(0.04), 1000.0)
        self.assertAlmostEqual(bond().clean_price(0.04), 1081.11, places=2)

    def test_price_falls_as_yield_rises(self):
        prices = [bond().clean_price(y) for y in (0.02, 0.04, 0.06, 0.08)]
        self.assertEqual(prices, sorted(prices, reverse=True))

    def test_semiannual_par(self):
        b = bond(freq=2)
        self.assertAlmostEqual(b.clean_price(0.05), 1000.0, places=9)
        self.assertEqual(b.coupon_payment, 25.0)

    def test_quarterly_and_monthly_par(self):
        for freq in (4, 12):
            self.assertAlmostEqual(bond(freq=freq).clean_price(0.05),
                                   1000.0, places=7)

    def test_zero_coupon_bond_via_bond_class(self):
        b = bond(coupon_rate=0.0)
        self.assertAlmostEqual(b.clean_price(0.04), 1000 / 1.04 ** 10, places=9)
        self.assertAlmostEqual(b.clean_price(0.04), 675.56, places=2)

    def test_dirty_equals_clean_plus_accrued_between_dates(self):
        b = bond(freq=2, settlement=date(2026, 4, 15), maturity=date(2028, 1, 15))
        self.assertAlmostEqual(
            b.dirty_price(0.05), b.clean_price(0.05) + b.accrued_interest(),
            places=9)

    def test_current_yield(self):
        b = bond()
        self.assertAlmostEqual(b.current_yield(clean_price=926.3991294859),
                               50 / 926.3991294859, places=10)
        self.assertAlmostEqual(b.current_yield(yield_rate=0.05), 0.05, places=10)


class TestAccruedAndSchedule(unittest.TestCase):
    def test_accrued_zero_on_coupon_date(self):
        b = bond(freq=2, settlement=date(2026, 1, 15), maturity=date(2028, 1, 15))
        self.assertEqual(b.accrued_interest(), 0.0)
        self.assertEqual(b.fraction_to_next_coupon(), 1.0)

    def test_accrued_mid_period_30_360(self):
        # Prev 15 Jan, settlement 15 Apr, next 15 Jul, semiannual 25 coupon:
        # 30/360 days accrued = 90 of 180 -> half the coupon = 12.50.
        b = bond(freq=2, settlement=date(2026, 4, 15), maturity=date(2028, 1, 15))
        self.assertAlmostEqual(b.accrued_interest(), 12.50, places=9)
        self.assertAlmostEqual(b.fraction_to_next_coupon(), 0.5, places=12)

    def test_accrued_actual_actual(self):
        # 15 Jan -> 15 Apr = 90 actual days; period 15 Jan -> 15 Jul = 181.
        b = bond(freq=2, settlement=date(2026, 4, 15),
                 maturity=date(2028, 1, 15), day_count="actual/actual")
        self.assertAlmostEqual(b.accrued_interest(), 25 * 90 / 181, places=9)

    def test_schedule_dates_and_count(self):
        b = bond(freq=2, settlement=date(2026, 4, 15), maturity=date(2028, 1, 15))
        self.assertEqual(
            b.coupon_dates(),
            [date(2026, 7, 15), date(2027, 1, 15),
             date(2027, 7, 15), date(2028, 1, 15)])
        self.assertEqual(b.previous_coupon_date(), date(2026, 1, 15))
        self.assertEqual(b.next_coupon_date(), date(2026, 7, 15))

    def test_schedule_cash_flows_principal_at_maturity(self):
        flows = bond(freq=2).cash_flows()
        self.assertEqual(len(flows), 20)
        self.assertTrue(all(cf.coupon == 25.0 for cf in flows))
        self.assertTrue(all(cf.principal == 0.0 for cf in flows[:-1]))
        self.assertEqual(flows[-1].principal, 1000.0)
        self.assertEqual(flows[-1].amount, 1025.0)

    def test_settlement_on_coupon_date_excludes_that_coupon(self):
        b = bond(freq=1, settlement=date(2027, 1, 1))
        self.assertEqual(b.coupon_dates()[0], date(2028, 1, 1))
        self.assertEqual(len(b.coupon_dates()), 9)

    def test_month_end_schedule_does_not_drift(self):
        b = bond(freq=2, settlement=date(2026, 1, 1), maturity=date(2027, 8, 31))
        self.assertEqual(
            b.coupon_dates(),
            [date(2026, 2, 28), date(2026, 8, 31),
             date(2027, 2, 28), date(2027, 8, 31)])

    def test_add_months_clamps(self):
        self.assertEqual(add_months(date(2026, 8, 31), -6), date(2026, 2, 28))
        self.assertEqual(add_months(date(2024, 8, 31), -6), date(2024, 2, 29))
        self.assertEqual(add_months(date(2026, 1, 15), 12), date(2027, 1, 15))


class TestYtm(unittest.TestCase):
    def test_ytm_of_par_is_coupon(self):
        self.assertAlmostEqual(bond().ytm(1000.0), 0.05, places=10)

    def test_ytm_textbook_discount(self):
        self.assertAlmostEqual(bond().ytm(926.3991294859), 0.06, places=9)

    def test_price_yield_inverse_round_trip(self):
        for freq in (1, 2, 4, 12):
            for y in (0.001, 0.03, 0.05, 0.09, 0.25):
                b = bond(freq=freq)
                self.assertAlmostEqual(b.ytm(b.clean_price(y)), y, places=8)

    def test_price_yield_inverse_between_coupon_dates(self):
        b = bond(freq=2, settlement=date(2026, 4, 15), maturity=date(2031, 1, 15))
        for y in (0.02, 0.055):
            self.assertAlmostEqual(b.ytm(b.clean_price(y)), y, places=8)

    def test_negative_yield_supported(self):
        # Price above undiscounted cash flows (10*50 + 1000 = 1500).
        b = bond()
        y = b.ytm(1550.0)
        self.assertLess(y, 0.0)
        self.assertGreater(y, -1.0)
        self.assertAlmostEqual(b.clean_price(y), 1550.0, places=6)

    def test_ytm_rejects_nonpositive_price(self):
        with self.assertRaises(ValueError):
            bond().ytm(0.0)
        with self.assertRaises(ValueError):
            bond().ytm(-10.0)


class TestRisk(unittest.TestCase):
    def test_zero_coupon_duration_equals_maturity(self):
        b = bond(coupon_rate=0.0)
        self.assertAlmostEqual(b.macaulay_duration(0.04), 10.0, places=9)
        self.assertEqual(zero_coupon_duration(10), 10.0)

    def test_par_bond_macaulay_formula(self):
        # Annual par bond: D = (1+y)/y * (1 - (1+y)^-n), y=5%, n=10.
        expected = 1.05 / 0.05 * (1 - 1.05 ** -10)
        self.assertAlmostEqual(expected, 8.1078, places=4)
        self.assertAlmostEqual(bond().macaulay_duration(0.05), expected, places=9)

    def test_modified_is_macaulay_over_one_plus_y_over_m(self):
        b = bond(freq=2)
        y = 0.06
        self.assertAlmostEqual(
            b.modified_duration(y),
            b.macaulay_duration(y) / (1 + y / 2), places=12)

    def test_convexity_positive(self):
        self.assertGreater(bond().convexity(0.06), 0.0)
        self.assertAlmostEqual(bond().convexity(0.06), 72.5693, places=3)

    def test_dv01_value_and_pv01_alias(self):
        b = bond()
        self.assertAlmostEqual(b.dv01(0.06),
                               b.modified_duration(0.06) * b.dirty_price(0.06) * 1e-4,
                               places=12)
        self.assertAlmostEqual(b.dv01(0.06), 0.7013, places=3)
        self.assertEqual(b.pv01(0.06), b.dv01(0.06))

    def test_duration_convexity_approx_small_shift(self):
        b = bond()
        for dy in (0.0001, -0.0001, 0.001, -0.001):
            est = b.estimate_price_change(0.06, dy)
            exact = b.dirty_price(0.06 + dy) - b.dirty_price(0.06)
            self.assertAlmostEqual(est, exact, delta=0.01)

    def test_duration_convexity_approx_beats_duration_only(self):
        b = bond()
        dy = 0.01
        exact = b.dirty_price(0.07) - b.dirty_price(0.06)
        with_cvx = b.estimate_price_change(0.06, dy)
        dur_only = -b.modified_duration(0.06) * b.dirty_price(0.06) * dy
        self.assertLess(abs(with_cvx - exact), abs(dur_only - exact))
        self.assertAlmostEqual(exact, -66.87, places=2)

    def test_higher_coupon_shorter_duration(self):
        low = bond(coupon_rate=0.02).macaulay_duration(0.05)
        high = bond(coupon_rate=0.08).macaulay_duration(0.05)
        self.assertLess(high, low)


class TestZeroCoupon(unittest.TestCase):
    def test_price_and_yield_inverse(self):
        p = zero_coupon_price(1000, 0.04, 10)
        self.assertAlmostEqual(p, 675.56, places=2)
        self.assertAlmostEqual(zero_coupon_yield(p, 1000, 10), 0.04, places=12)

    def test_semiannual_compounding(self):
        p = zero_coupon_price(1000, 0.04, 10, freq=2)
        self.assertAlmostEqual(p, 1000 / 1.02 ** 20, places=9)
        self.assertAlmostEqual(zero_coupon_yield(p, 1000, 10, freq=2),
                               0.04, places=12)

    def test_zero_validation(self):
        with self.assertRaises(ValueError):
            zero_coupon_price(0, 0.04, 10)
        with self.assertRaises(ValueError):
            zero_coupon_price(1000, 0.04, 0)
        with self.assertRaises(ValueError):
            zero_coupon_yield(-1, 1000, 10)


class TestValidation(unittest.TestCase):
    def test_maturity_must_be_after_settlement(self):
        with self.assertRaises(ValueError):
            bond(maturity=date(2026, 1, 1))
        with self.assertRaises(ValueError):
            bond(maturity=date(2025, 1, 1))

    def test_freq_validation(self):
        for bad in (0, 3, 6, -2):
            with self.assertRaises(ValueError):
                bond(freq=bad)

    def test_face_and_coupon_validation(self):
        with self.assertRaises(ValueError):
            bond(face=0)
        with self.assertRaises(ValueError):
            bond(face=-100)
        with self.assertRaises(ValueError):
            bond(coupon_rate=-0.01)

    def test_day_count_validation(self):
        with self.assertRaises(ValueError):
            bond(day_count="actual/360")

    def test_yield_floor_validation(self):
        with self.assertRaises(ValueError):
            bond(freq=1).clean_price(-1.0)
        with self.assertRaises(ValueError):
            bond(freq=2).clean_price(-2.5)
        # But a mild negative yield prices fine.
        self.assertGreater(bond(freq=2).clean_price(-0.01), 1000.0)


if __name__ == "__main__":
    unittest.main()

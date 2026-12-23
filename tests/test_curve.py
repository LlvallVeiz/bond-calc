import math
import unittest

from bond_calc.curve import (
    SpotPoint,
    bootstrap_spot_rates,
    discount_factor,
    fit_nelson_siegel,
    forward_rate,
    forward_rates,
    interpolate_spot,
    nelson_siegel_yield,
    price_cash_flows,
)

PAR = [(1, 0.02), (2, 0.025), (3, 0.03), (4, 0.032), (5, 0.035)]


class TestBootstrap(unittest.TestCase):
    def test_first_spot_equals_first_par(self):
        spots = bootstrap_spot_rates(PAR)
        self.assertAlmostEqual(spots[0].spot_rate, 0.02, places=12)

    def test_second_spot_manual_formula(self):
        # s2 = ((100+2.5)/(100 - 2.5/1.02))**0.5 - 1
        expected = ((102.5) / (100 - 2.5 / 1.02)) ** 0.5 - 1
        spots = bootstrap_spot_rates(PAR)
        self.assertAlmostEqual(spots[1].spot_rate, expected, places=12)
        self.assertAlmostEqual(spots[1].spot_rate, 0.025063, places=6)

    def test_bootstrap_reprices_par_bonds_to_par(self):
        spots = bootstrap_spot_rates(PAR)
        for n, par in PAR:
            coupon = 100 * par
            flows = [(float(i), coupon) for i in range(1, n)]
            flows.append((float(n), 100 + coupon))
            self.assertAlmostEqual(price_cash_flows(spots, flows), 100.0, places=8)

    def test_flat_par_curve_gives_flat_spots(self):
        spots = bootstrap_spot_rates([(i, 0.04) for i in range(1, 6)])
        for s in spots:
            self.assertAlmostEqual(s.spot_rate, 0.04, places=10)

    def test_discount_factor(self):
        spots = bootstrap_spot_rates(PAR)
        self.assertAlmostEqual(spots[0].discount_factor, 1 / 1.02, places=12)
        self.assertAlmostEqual(discount_factor(spots, 1), 1 / 1.02, places=12)
        self.assertEqual(discount_factor(spots, 0), 1.0)

    def test_bootstrap_validation(self):
        with self.assertRaises(ValueError):
            bootstrap_spot_rates([])
        with self.assertRaises(ValueError):
            bootstrap_spot_rates([(2, 0.03)])          # must start at 1
        with self.assertRaises(ValueError):
            bootstrap_spot_rates([(1, 0.02), (3, 0.03)])  # gap


class TestForwardsAndInterpolation(unittest.TestCase):
    def setUp(self):
        self.spots = bootstrap_spot_rates(PAR)

    def test_forward_rate_formula(self):
        s1, s2 = self.spots[0].spot_rate, self.spots[1].spot_rate
        expected = (1 + s2) ** 2 / (1 + s1) - 1
        self.assertAlmostEqual(forward_rate(self.spots, 1, 2), expected, places=12)
        self.assertAlmostEqual(expected, 0.030151, places=6)

    def test_forward_rates_table(self):
        fwds = forward_rates(self.spots)
        self.assertEqual(len(fwds), 5)
        self.assertEqual(fwds[0], (0.0, 1.0, self.spots[0].spot_rate))
        # Compounding the forwards reproduces the 5y discount factor.
        growth = 1.0
        for start, end, rate in fwds:
            growth *= (1 + rate) ** (end - start)
        self.assertAlmostEqual(1 / growth, self.spots[-1].discount_factor,
                               places=10)

    def test_interpolation_endpoints_and_midpoint(self):
        self.assertAlmostEqual(interpolate_spot(self.spots, 1), 0.02, places=12)
        self.assertAlmostEqual(interpolate_spot(self.spots, 5),
                               self.spots[-1].spot_rate, places=12)
        mid = interpolate_spot(self.spots, 2.5)
        expected = (self.spots[1].spot_rate + self.spots[2].spot_rate) / 2
        self.assertAlmostEqual(mid, expected, places=12)
        self.assertAlmostEqual(mid, 0.027633, places=6)

    def test_interpolation_flat_extrapolation(self):
        self.assertEqual(interpolate_spot(self.spots, 0.5),
                         self.spots[0].spot_rate)
        self.assertEqual(interpolate_spot(self.spots, 30),
                         self.spots[-1].spot_rate)

    def test_forward_validation(self):
        with self.assertRaises(ValueError):
            forward_rate(self.spots, 2, 2)
        with self.assertRaises(ValueError):
            forward_rate(self.spots, 3, 1)
        with self.assertRaises(ValueError):
            interpolate_spot(self.spots, -1)


class TestNelsonSiegel(unittest.TestCase):
    def test_long_run_limit_is_beta0(self):
        y = nelson_siegel_yield(1000, 0.045, -0.02, 0.01, 1.5)
        self.assertAlmostEqual(y, 0.045, places=4)

    def test_short_run_limit_is_beta0_plus_beta1(self):
        self.assertAlmostEqual(
            nelson_siegel_yield(0, 0.045, -0.02, 0.01, 1.5), 0.025, places=12)

    def test_fit_recovers_synthetic_curve(self):
        true = dict(beta0=0.045, beta1=-0.02, beta2=0.015, tau=1.8)
        points = [(t, nelson_siegel_yield(t, **true))
                  for t in (0.5, 1, 2, 3, 5, 7, 10)]
        fit = fit_nelson_siegel(points)
        self.assertLess(fit["sse"], 1e-8)
        for t, y in points:
            fitted = nelson_siegel_yield(
                t, fit["beta0"], fit["beta1"], fit["beta2"], fit["tau"])
            self.assertAlmostEqual(fitted, y, delta=1e-4)

    def test_fit_on_bootstrapped_spots_is_close(self):
        spots = bootstrap_spot_rates(PAR)
        fit = fit_nelson_siegel([(s.maturity_years, s.spot_rate) for s in spots])
        for s in spots:
            fitted = nelson_siegel_yield(
                s.maturity_years, fit["beta0"], fit["beta1"],
                fit["beta2"], fit["tau"])
            self.assertAlmostEqual(fitted, s.spot_rate, delta=0.001)

    def test_ns_validation(self):
        with self.assertRaises(ValueError):
            nelson_siegel_yield(1, 0.04, 0.0, 0.0, 0)
        with self.assertRaises(ValueError):
            fit_nelson_siegel([(1, 0.02), (2, 0.03)])


class TestSpotPoint(unittest.TestCase):
    def test_discount_factor_property(self):
        p = SpotPoint(2.0, 0.025063)
        self.assertAlmostEqual(p.discount_factor, 1 / 1.025063 ** 2, places=12)
        self.assertTrue(math.isfinite(p.discount_factor))


if __name__ == "__main__":
    unittest.main()

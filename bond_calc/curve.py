"""Yield-curve tools: bootstrapping, forwards, interpolation, Nelson-Siegel.

Bootstrapping
-------------
Input is a set of *par yields* for annual-coupon bonds maturing in
1, 2, ..., n years (consecutive integer maturities, face 100, price
100).  Spot rates ``s_i`` are recovered sequentially.  For maturity
``n`` with annual coupon ``C = 100 * par_yield_n``::

    100 = sum_{i=1}^{n-1} C / (1 + s_i)**i  +  (100 + C) / (1 + s_n)**n

so, with the earlier spots already known::

    s_n = ((100 + C) / (100 - sum_{i=1}^{n-1} C/(1+s_i)**i)) ** (1/n) - 1

For ``n = 1`` this reduces to ``s_1 = par_yield_1``.  Repriced at the
bootstrapped spots, every input par bond is worth exactly 100 (the
tests verify this).

Forward rates
-------------
The one-year forward rate starting in year ``i-1`` implied by spots
``s_{i-1}`` and ``s_i`` is::

    f(i-1, i) = (1 + s_i)**i / (1 + s_{i-1})**(i-1) - 1

and generally ``f(a, b) = ((1+s_b)**b / (1+s_a)**a) ** (1/(b-a)) - 1``
using interpolated spots for non-integer tenors.

Interpolation is **linear in the spot rate** between bootstrapped
points and flat outside the range (documented simplification; linear
interpolation of rates can imply slightly jagged forwards).

Nelson-Siegel
-------------
``nelson_siegel_yield`` evaluates the classic parametric curve::

    y(t) = b0 + b1 * (1 - exp(-t/tau)) / (t/tau)
              + b2 * ((1 - exp(-t/tau)) / (t/tau) - exp(-t/tau))

``fit_nelson_siegel`` fits it to (tenor, yield) points by scanning a
grid of ``tau`` values and solving the resulting linear least-squares
problem for ``(b0, b1, b2)`` exactly (3x3 normal equations, Gaussian
elimination — stdlib only), keeping the tau with the smallest SSE.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = [
    "SpotPoint",
    "bootstrap_spot_rates",
    "forward_rates",
    "forward_rate",
    "interpolate_spot",
    "discount_factor",
    "price_cash_flows",
    "nelson_siegel_yield",
    "fit_nelson_siegel",
]


@dataclass(frozen=True)
class SpotPoint:
    maturity_years: float
    spot_rate: float

    @property
    def discount_factor(self) -> float:
        return 1.0 / (1.0 + self.spot_rate) ** self.maturity_years


def bootstrap_spot_rates(par_yields: list[tuple[int, float]]) -> list[SpotPoint]:
    """Bootstrap annual spot rates from par yields.

    *par_yields* is a list of ``(maturity_years, par_yield_decimal)``
    with consecutive integer maturities starting at 1.
    """
    if not par_yields:
        raise ValueError("par_yields must not be empty")
    points = sorted(par_yields)
    maturities = [m for m, _ in points]
    if maturities != list(range(1, len(points) + 1)):
        raise ValueError(
            "par yields must have consecutive integer maturities starting "
            f"at 1 year, got {maturities}"
        )
    spots: list[SpotPoint] = []
    for n, par in points:
        if not math.isfinite(par) or par <= -1:
            raise ValueError(f"par yield must be > -100%, got {par!r}")
        coupon = 100.0 * par
        pv_known = sum(
            coupon / (1.0 + s.spot_rate) ** s.maturity_years for s in spots
        )
        remainder = 100.0 - pv_known
        if remainder <= 0:
            raise ValueError(
                f"cannot bootstrap {n}y spot: known coupons already worth "
                f"{pv_known:.4f} >= par 100 (inconsistent par yields)"
            )
        spot = ((100.0 + coupon) / remainder) ** (1.0 / n) - 1.0
        spots.append(SpotPoint(float(n), spot))
    return spots


def _check_spots(spots: list[SpotPoint]) -> list[SpotPoint]:
    if not spots:
        raise ValueError("spot curve must not be empty")
    return sorted(spots, key=lambda s: s.maturity_years)


def interpolate_spot(spots: list[SpotPoint], years: float) -> float:
    """Linear interpolation of the spot rate; flat extrapolation outside."""
    pts = _check_spots(spots)
    if not math.isfinite(years) or years < 0:
        raise ValueError(f"years must be >= 0, got {years!r}")
    if years <= pts[0].maturity_years:
        return pts[0].spot_rate
    if years >= pts[-1].maturity_years:
        return pts[-1].spot_rate
    for a, b in zip(pts, pts[1:]):
        if a.maturity_years <= years <= b.maturity_years:
            frac = (years - a.maturity_years) / (b.maturity_years - a.maturity_years)
            return a.spot_rate + frac * (b.spot_rate - a.spot_rate)
    raise AssertionError("unreachable")  # pragma: no cover


def discount_factor(spots: list[SpotPoint], years: float) -> float:
    """``1 / (1 + s(years)) ** years`` with interpolated spot ``s``."""
    if years == 0:
        _check_spots(spots)
        return 1.0
    return 1.0 / (1.0 + interpolate_spot(spots, years)) ** years


def forward_rates(spots: list[SpotPoint]) -> list[tuple[float, float, float]]:
    """One-period forwards ``(start_year, end_year, rate)`` for each point.

    The first entry is ``(0, t1, s1)``; later entries use
    ``f = (1+s_i)**t_i / (1+s_{i-1})**t_{i-1}`` annualised over the gap.
    """
    pts = _check_spots(spots)
    out = [(0.0, pts[0].maturity_years, pts[0].spot_rate)]
    for prev, cur in zip(pts, pts[1:]):
        gap = cur.maturity_years - prev.maturity_years
        ratio = (1.0 + cur.spot_rate) ** cur.maturity_years / (
            1.0 + prev.spot_rate
        ) ** prev.maturity_years
        out.append((prev.maturity_years, cur.maturity_years, ratio ** (1.0 / gap) - 1.0))
    return out


def forward_rate(spots: list[SpotPoint], start_years: float, end_years: float) -> float:
    """Annualised forward rate between two tenors (interpolated spots)."""
    if not (0 <= start_years < end_years):
        raise ValueError(
            f"need 0 <= start < end, got start={start_years!r}, end={end_years!r}"
        )
    s_start = interpolate_spot(spots, start_years) if start_years > 0 else 0.0
    s_end = interpolate_spot(spots, end_years)
    ratio = (1.0 + s_end) ** end_years
    if start_years > 0:
        ratio /= (1.0 + s_start) ** start_years
    return ratio ** (1.0 / (end_years - start_years)) - 1.0


def price_cash_flows(spots: list[SpotPoint],
                     cash_flows: list[tuple[float, float]]) -> float:
    """Present value of ``(years_from_now, amount)`` pairs on the spot curve."""
    return sum(amount * discount_factor(spots, t) for t, amount in cash_flows)


# -- Nelson-Siegel ------------------------------------------------------------


def nelson_siegel_yield(years: float, beta0: float, beta1: float,
                        beta2: float, tau: float) -> float:
    """Nelson-Siegel yield at tenor *years* (see module docstring)."""
    if tau <= 0:
        raise ValueError(f"tau must be > 0, got {tau!r}")
    if years < 0:
        raise ValueError(f"years must be >= 0, got {years!r}")
    if years == 0:
        return beta0 + beta1  # limit of the formula as t -> 0
    x = years / tau
    loading1 = (1.0 - math.exp(-x)) / x
    loading2 = loading1 - math.exp(-x)
    return beta0 + beta1 * loading1 + beta2 * loading2


def _solve_3x3(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting for a 3x3 system."""
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(3):
        pivot = max(range(col, 3), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-14:
            raise ValueError("singular system in Nelson-Siegel fit")
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(3):
            if r != col:
                factor = m[r][col] / m[col][col]
                for c in range(col, 4):
                    m[r][c] -= factor * m[col][c]
    return [m[i][3] / m[i][i] for i in range(3)]


def fit_nelson_siegel(points: list[tuple[float, float]]) -> dict:
    """Least-squares Nelson-Siegel fit to ``(tenor_years, yield_decimal)``.

    Returns dict with ``beta0, beta1, beta2, tau, sse``.
    """
    if len(points) < 4:
        raise ValueError("need at least 4 points to fit Nelson-Siegel")
    for t, y in points:
        if t <= 0 or not math.isfinite(y):
            raise ValueError(f"invalid curve point ({t!r}, {y!r})")

    best: dict | None = None
    tau = 0.1
    while tau <= 30.0:
        # Design matrix rows: [1, loading1, loading2]
        rows = []
        for t, _ in points:
            x = t / tau
            l1 = (1.0 - math.exp(-x)) / x
            l2 = l1 - math.exp(-x)
            rows.append([1.0, l1, l2])
        # Normal equations A^T A beta = A^T y
        ata = [[sum(r[i] * r[j] for r in rows) for j in range(3)] for i in range(3)]
        aty = [sum(r[i] * y for r, (_, y) in zip(rows, points)) for i in range(3)]
        try:
            beta = _solve_3x3(ata, aty)
        except ValueError:
            tau *= 1.05
            continue
        sse = sum(
            (nelson_siegel_yield(t, beta[0], beta[1], beta[2], tau) - y) ** 2
            for t, y in points
        )
        if best is None or sse < best["sse"]:
            best = {"beta0": beta[0], "beta1": beta[1], "beta2": beta[2],
                    "tau": tau, "sse": sse}
        tau *= 1.05
    if best is None:  # pragma: no cover
        raise ValueError("Nelson-Siegel fit failed")
    return best

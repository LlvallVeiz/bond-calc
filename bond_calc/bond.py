"""Fixed-rate coupon bonds and zero-coupon bonds.

Conventions (all rates in this module are *decimals*: 0.05 means 5%):

* A bond pays a fixed coupon ``C = face * coupon_rate / freq`` on each
  coupon date and redeems at ``face`` on the maturity date.
* Coupon dates are generated **backwards from maturity** in steps of
  ``12 / freq`` months, so the schedule is regular by construction.
  Month-end dates are clamped (e.g. 31 Aug minus 6 months -> 28/29 Feb);
  each step is computed from the maturity date itself, not chained, so
  clamping does not drift (31 Aug -> 28 Feb -> 31 Aug, not 28 Aug).
* Settlement on a coupon date: that day's coupon is *not* received by
  the buyer, accrued interest is zero, and the next coupon is one full
  period away (``w = 1``).

Pricing between coupon dates
----------------------------
Let ``w`` be the fraction of the current coupon period still remaining
at settlement (``0 < w <= 1``), ``m = freq`` and ``y`` the annual yield
compounded ``m`` times per year.  The *dirty* (invoice) price discounts
every remaining cash flow ``CF_i`` (``i = 0`` for the next coupon) by a
fractional first period::

    dirty = sum_i  CF_i / (1 + y/m) ** (w + i)
    accrued = C * (1 - w)
    clean = dirty - accrued

``w`` is measured with the chosen day-count convention:

* ``30/360``: ``w = days30(settlement, next) / (360/m)``
* ``actual/actual``: ``w = actual(settlement, next) / actual(prev, next)``

Defining accrued as ``C * (1 - w)`` keeps ``dirty = clean + accrued``
exact and matches the textbook accrued formulas
``C * days30(prev, settlement)/(360/m)`` resp.
``C * actual(prev, settlement)/actual(prev, next)`` in all regular cases
(they can differ by a day only at 30/360 month-end boundaries, where the
``w`` form is the one consistent with the discounting).

Yield to maturity
-----------------
``ytm(clean_price)`` solves ``dirty(y) = clean_price + accrued`` by
bisection on a bracket that is expanded until it straddles the root,
followed by guarded Newton refinement using
``d(dirty)/dy = -modified_duration * dirty``.

Negative yields are supported down to (but not including) ``y = -freq``,
where ``1 + y/m`` reaches zero and the price diverges.  A clean price
above the undiscounted sum of the remaining cash flows therefore yields
a negative YTM; it is not an error.  ``y <= -freq`` is rejected wherever
a yield is an input, because the discount factor is undefined there.

Duration / convexity
--------------------
With ``t_i = (w + i)/m`` years to cash flow ``i`` and ``PV_i`` its
present value at yield ``y``::

    Macaulay duration  D     = sum(t_i * PV_i) / dirty
    modified duration  D_mod = D / (1 + y/m)
    convexity          Cvx   = (1/dirty) * d2(dirty)/dy2
                             = sum(PV_i * (w+i)(w+i+1)) / (m^2 (1+y/m)^2 dirty)
    DV01 (= PV01)            = D_mod * dirty * 0.0001

DV01 is computed on the dirty price because accrued interest does not
depend on yield, so ``d(clean) = d(dirty)``; on a coupon date the two
coincide.  The duration+convexity price-change estimate for a yield
shift ``dy`` is ``dP ~= -D_mod * P * dy + 0.5 * Cvx * P * dy^2``.
"""

from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from datetime import date

from .daycount import actual_days, normalise_day_count, thirty_360_us_days

__all__ = [
    "VALID_FREQUENCIES",
    "Bond",
    "CashFlow",
    "add_months",
    "zero_coupon_price",
    "zero_coupon_yield",
    "zero_coupon_duration",
]

VALID_FREQUENCIES = (1, 2, 4, 12)


def _validate_freq(freq: int) -> int:
    if freq not in VALID_FREQUENCIES:
        raise ValueError(
            f"coupon frequency must be one of {VALID_FREQUENCIES} "
            f"(payments per year), got {freq!r}"
        )
    return int(freq)


def _validate_yield(yield_rate: float, freq: int) -> float:
    if not math.isfinite(yield_rate):
        raise ValueError(f"yield must be finite, got {yield_rate!r}")
    if yield_rate <= -freq:
        raise ValueError(
            f"yield {yield_rate} is at or below -freq ({-freq}); "
            "1 + yield/freq must be positive for discounting to be defined"
        )
    return float(yield_rate)


def add_months(d: date, months: int) -> date:
    """Return *d* shifted by *months* (may be negative), clamping the day."""
    total = (d.year * 12 + (d.month - 1)) + months
    year, month0 = divmod(total, 12)
    month = month0 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


@dataclass(frozen=True)
class CashFlow:
    """One remaining payment of a bond."""

    payment_date: date
    coupon: float
    principal: float

    @property
    def amount(self) -> float:
        return self.coupon + self.principal


@dataclass(frozen=True)
class Bond:
    """A fixed-rate coupon bond.

    Parameters are decimals for rates (``coupon_rate=0.05`` = 5% per year).
    """

    face: float
    coupon_rate: float
    freq: int
    maturity: date
    settlement: date
    day_count: str = "30/360"

    def __post_init__(self) -> None:
        if not math.isfinite(self.face) or self.face <= 0:
            raise ValueError(f"face value must be > 0, got {self.face!r}")
        if not math.isfinite(self.coupon_rate) or self.coupon_rate < 0:
            raise ValueError(f"coupon rate must be >= 0, got {self.coupon_rate!r}")
        _validate_freq(self.freq)
        if not isinstance(self.maturity, date) or not isinstance(self.settlement, date):
            raise ValueError("maturity and settlement must be datetime.date values")
        if self.maturity <= self.settlement:
            raise ValueError(
                f"maturity ({self.maturity.isoformat()}) must be after "
                f"settlement ({self.settlement.isoformat()})"
            )
        object.__setattr__(self, "day_count", normalise_day_count(self.day_count))

    # -- schedule ---------------------------------------------------------

    @property
    def coupon_payment(self) -> float:
        """Coupon paid each period: ``face * coupon_rate / freq``."""
        return self.face * self.coupon_rate / self.freq

    @property
    def annual_coupon(self) -> float:
        return self.face * self.coupon_rate

    def coupon_dates(self) -> list[date]:
        """All coupon dates strictly after settlement, up to maturity.

        Generated backwards from maturity in steps of ``12/freq`` months.
        """
        step = 12 // self.freq
        dates: list[date] = []
        k = 0
        while True:
            d = add_months(self.maturity, -step * k)
            if d <= self.settlement:
                break
            dates.append(d)
            k += 1
        dates.reverse()
        return dates

    def previous_coupon_date(self) -> date:
        """The (theoretical) coupon date on or before settlement."""
        step = 12 // self.freq
        k = 0
        while True:
            d = add_months(self.maturity, -step * k)
            if d <= self.settlement:
                return d
            k += 1

    def next_coupon_date(self) -> date:
        return self.coupon_dates()[0]

    def cash_flows(self) -> list[CashFlow]:
        """Remaining cash flows; principal is repaid with the last coupon."""
        dates = self.coupon_dates()
        flows = []
        for i, d in enumerate(dates):
            principal = self.face if i == len(dates) - 1 else 0.0
            flows.append(CashFlow(d, self.coupon_payment, principal))
        return flows

    # -- accrued / fractional period -------------------------------------

    def fraction_to_next_coupon(self) -> float:
        """``w``: fraction of the current coupon period remaining, in (0, 1]."""
        nxt = self.next_coupon_date()
        if self.day_count == "30/360":
            w = thirty_360_us_days(self.settlement, nxt) / (360.0 / self.freq)
        else:  # actual/actual ICMA-style
            prev = self.previous_coupon_date()
            period = actual_days(prev, nxt)
            w = actual_days(self.settlement, nxt) / period
        # Guard against 30/360 month-end quirks pushing w marginally
        # outside (0, 1]; the economics require that range.
        return min(max(w, 1e-12), 1.0)

    def accrued_interest(self) -> float:
        """Accrued interest owed to the seller: ``coupon * (1 - w)``."""
        return self.coupon_payment * (1.0 - self.fraction_to_next_coupon())

    # -- pricing ----------------------------------------------------------

    def dirty_price(self, yield_rate: float) -> float:
        """Invoice price: present value of all remaining cash flows."""
        y = _validate_yield(yield_rate, self.freq)
        w = self.fraction_to_next_coupon()
        base = 1.0 + y / self.freq
        return sum(
            cf.amount / base ** (w + i) for i, cf in enumerate(self.cash_flows())
        )

    def clean_price(self, yield_rate: float) -> float:
        """Quoted price: dirty price minus accrued interest."""
        return self.dirty_price(yield_rate) - self.accrued_interest()

    def current_yield(self, clean_price: float | None = None,
                      yield_rate: float | None = None) -> float:
        """Annual coupon divided by clean price.

        Give either ``clean_price`` directly or a ``yield_rate`` to price
        the bond from.
        """
        if clean_price is None:
            if yield_rate is None:
                raise ValueError("current_yield needs clean_price or yield_rate")
            clean_price = self.clean_price(yield_rate)
        if clean_price <= 0:
            raise ValueError(f"clean price must be > 0, got {clean_price!r}")
        return self.annual_coupon / clean_price

    # -- yield to maturity -------------------------------------------------

    def ytm(self, clean_price: float, tol: float = 1e-12) -> float:
        """Yield to maturity implied by a clean price (decimal).

        Bisection on an expanding bracket, then guarded Newton steps.
        Supports negative yields down to ``-freq`` (exclusive); raises
        ``ValueError`` for a non-positive price.
        """
        if not math.isfinite(clean_price) or clean_price <= 0:
            raise ValueError(f"clean price must be > 0, got {clean_price!r}")
        target_dirty = clean_price + self.accrued_interest()

        def f(y: float) -> float:
            return self.dirty_price(y) - target_dirty

        # Low end: just above -freq the price diverges to +inf, so f > 0
        # there for any finite target.  Start at a mild negative yield
        # and walk towards -freq only if needed (very high prices).
        lo = -0.99 * self.freq
        while f(lo) < 0:
            # Move halfway (in 1+y/m space) closer to the singularity.
            lo = -self.freq + (lo + self.freq) / 2.0
            if lo + self.freq < 1e-15:
                raise ValueError(
                    "clean price is too high to imply a yield above -freq"
                )
        # High end: expand until the price falls below the target.
        hi = 1.0
        while f(hi) > 0:
            hi = hi * 2.0 + 1.0
            if hi > 1e12:
                raise ValueError("clean price is too low to imply a finite yield")

        # Bisection: f(lo) > 0 > f(hi), f decreasing.
        for _ in range(200):
            mid = 0.5 * (lo + hi)
            if hi - lo < tol:
                break
            if f(mid) > 0:
                lo = mid
            else:
                hi = mid
        y = 0.5 * (lo + hi)

        # Newton refinement, kept inside the bisection bracket.
        for _ in range(50):
            price = self.dirty_price(y)
            deriv = -self.modified_duration(y) * price
            if deriv == 0:
                break
            step = (price - target_dirty) / deriv
            y_new = y - step
            if not (lo < y_new < hi):
                break
            y = y_new
            if abs(step) < tol:
                break
        return y

    # -- risk measures ------------------------------------------------------

    def _present_values(self, yield_rate: float) -> tuple[float, list[float]]:
        y = _validate_yield(yield_rate, self.freq)
        w = self.fraction_to_next_coupon()
        base = 1.0 + y / self.freq
        pvs = [
            cf.amount / base ** (w + i) for i, cf in enumerate(self.cash_flows())
        ]
        return w, pvs

    def macaulay_duration(self, yield_rate: float) -> float:
        """Present-value-weighted average time to cash flows, in years."""
        w, pvs = self._present_values(yield_rate)
        dirty = sum(pvs)
        return sum(((w + i) / self.freq) * pv for i, pv in enumerate(pvs)) / dirty

    def modified_duration(self, yield_rate: float) -> float:
        """``Macaulay / (1 + y/freq)``; ``dP/P ~= -D_mod * dy``."""
        y = _validate_yield(yield_rate, self.freq)
        return self.macaulay_duration(y) / (1.0 + y / self.freq)

    def convexity(self, yield_rate: float) -> float:
        """``(1/P) d2P/dy2`` in years^2; always positive for option-free bonds."""
        y = _validate_yield(yield_rate, self.freq)
        w, pvs = self._present_values(y)
        dirty = sum(pvs)
        base = 1.0 + y / self.freq
        numerator = sum(
            pv * (w + i) * (w + i + 1) for i, pv in enumerate(pvs)
        )
        return numerator / (self.freq ** 2 * base ** 2 * dirty)

    def dv01(self, yield_rate: float) -> float:
        """Price change (currency units) for a 1 bp yield rise, as a
        positive number: ``modified_duration * dirty * 0.0001``."""
        return self.modified_duration(yield_rate) * self.dirty_price(yield_rate) * 0.0001

    # PV01 is the same quantity under another name.
    pv01 = dv01

    def estimate_price_change(self, yield_rate: float, dy: float) -> float:
        """Duration+convexity estimate of the dirty-price change for shift *dy*.

        ``dP ~= -D_mod * P * dy + 0.5 * convexity * P * dy^2``.  The clean
        price changes by the same amount (accrued is yield-independent).
        """
        dirty = self.dirty_price(yield_rate)
        return (
            -self.modified_duration(yield_rate) * dirty * dy
            + 0.5 * self.convexity(yield_rate) * dirty * dy * dy
        )

    def analyze(self, yield_rate: float) -> dict:
        """All headline analytics at *yield_rate* in one dict."""
        dirty = self.dirty_price(yield_rate)
        accrued = self.accrued_interest()
        clean = dirty - accrued
        return {
            "clean_price": clean,
            "dirty_price": dirty,
            "accrued_interest": accrued,
            "current_yield": self.current_yield(clean_price=clean),
            "yield_to_maturity": yield_rate,
            "macaulay_duration": self.macaulay_duration(yield_rate),
            "modified_duration": self.modified_duration(yield_rate),
            "convexity": self.convexity(yield_rate),
            "dv01": self.dv01(yield_rate),
            "next_coupon_date": self.next_coupon_date(),
            "previous_coupon_date": self.previous_coupon_date(),
            "cash_flow_count": len(self.cash_flows()),
        }


# -- zero-coupon bonds --------------------------------------------------------


def _validate_zero(face: float, years: float, freq: int) -> None:
    if not math.isfinite(face) or face <= 0:
        raise ValueError(f"face value must be > 0, got {face!r}")
    if not math.isfinite(years) or years <= 0:
        raise ValueError(f"years to maturity must be > 0, got {years!r}")
    _validate_freq(freq)


def zero_coupon_price(face: float, yield_rate: float, years: float,
                      freq: int = 1) -> float:
    """Price of a zero-coupon bond: ``face / (1 + y/freq) ** (freq*years)``."""
    _validate_zero(face, years, freq)
    y = _validate_yield(yield_rate, freq)
    return face / (1.0 + y / freq) ** (freq * years)


def zero_coupon_yield(price: float, face: float, years: float,
                      freq: int = 1) -> float:
    """Yield of a zero-coupon bond: ``freq * ((face/price)**(1/(freq*years)) - 1)``."""
    _validate_zero(face, years, freq)
    if not math.isfinite(price) or price <= 0:
        raise ValueError(f"price must be > 0, got {price!r}")
    return freq * ((face / price) ** (1.0 / (freq * years)) - 1.0)


def zero_coupon_duration(years: float) -> float:
    """Macaulay duration of a zero-coupon bond equals its maturity."""
    if not math.isfinite(years) or years <= 0:
        raise ValueError(f"years to maturity must be > 0, got {years!r}")
    return float(years)

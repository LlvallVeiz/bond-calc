"""Day-count conventions used by :mod:`bond_calc`.

Two conventions are supported, and both are defined *exactly* as implemented
here (no hidden market-specific adjustments):

``30/360`` (US / NASD method, simplified February rule)
    Every month counts as 30 days and every year as 360 days::

        days = 360*(Y2 - Y1) + 30*(M2 - M1) + (D2' - D1')

    where ``D1' = min(D1, 30)`` and ``D2' = min(D2, 30)`` if ``D1' == 30``
    else ``D2``.  Additionally, if the start date is the last day of
    February it is treated as day 30, and if both dates are the last day
    of February the end date is also treated as day 30.  This is the
    common US (NASD) 30/360 rule used for US corporate/municipal bonds.
    It is *not* the European 30E/360 rule (which caps both days at 30
    unconditionally).

``actual/actual`` (ICMA-style, simplified)
    Accrued interest and the fractional first coupon period are measured
    with real calendar days relative to the actual coupon period that
    contains the settlement date::

        accrued fraction = actual days(prev coupon -> settlement)
                           / actual days(prev coupon -> next coupon)
        w (fraction to next coupon)
                         = actual days(settlement -> next coupon)
                           / actual days(prev coupon -> next coupon)

    This is the ICMA (formerly ISMA) actual/actual method as applied to a
    regular coupon period.  It is a simplification in one respect: for a
    long/short first or last coupon (odd first/last period) full ICMA
    rules split the period into quasi-coupon periods; this package always
    generates a regular schedule backwards from maturity, so every period
    is regular and no quasi-coupon splitting is needed.
"""

from __future__ import annotations

import calendar
from datetime import date

__all__ = [
    "DAY_COUNTS",
    "actual_days",
    "is_last_day_of_february",
    "thirty_360_us_days",
    "year_fraction_30_360",
    "normalise_day_count",
]

DAY_COUNTS = ("30/360", "actual/actual")

_ALIASES = {
    "30/360": "30/360",
    "30-360": "30/360",
    "thirty/360": "30/360",
    "actual/actual": "actual/actual",
    "actual-actual": "actual/actual",
    "act/act": "actual/actual",
    "icma": "actual/actual",
}


def normalise_day_count(value: str) -> str:
    """Return the canonical name for *value* or raise ``ValueError``."""
    key = str(value).strip().lower()
    if key not in _ALIASES:
        raise ValueError(
            f"unsupported day-count convention {value!r}; "
            f"expected one of {sorted(set(_ALIASES))}"
        )
    return _ALIASES[key]


def actual_days(start: date, end: date) -> int:
    """Real calendar days from *start* (exclusive) to *end* (inclusive)."""
    return (end - start).days


def is_last_day_of_february(d: date) -> bool:
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def thirty_360_us_days(start: date, end: date) -> int:
    """US (NASD) 30/360 day count from *start* to *end*.

    See the module docstring for the exact rule.  The result can be
    negative if ``end < start`` (the formula is applied as written).
    """
    d1 = start.day
    d2 = end.day
    start_feb_end = is_last_day_of_february(start)
    end_feb_end = is_last_day_of_february(end)
    if start_feb_end:
        d1 = 30
    if end_feb_end and start_feb_end:
        d2 = 30
    d1 = min(d1, 30)
    if d1 == 30:
        d2 = min(d2, 30)
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def year_fraction_30_360(start: date, end: date) -> float:
    """30/360 year fraction: US 30/360 days divided by 360."""
    return thirty_360_us_days(start, end) / 360.0

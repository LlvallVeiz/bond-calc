"""bond-calc: bond pricing & yield analytics (Python standard library only).

All rates in the Python API are decimals (0.05 = 5%); the CLI takes
percents.  See README.md for formulas and conventions.
"""

from .bond import (
    VALID_FREQUENCIES,
    Bond,
    CashFlow,
    add_months,
    zero_coupon_duration,
    zero_coupon_price,
    zero_coupon_yield,
)
from .curve import (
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
from .daycount import (
    actual_days,
    normalise_day_count,
    thirty_360_us_days,
    year_fraction_30_360,
)

__version__ = "0.1.0"

__all__ = [
    "VALID_FREQUENCIES",
    "Bond",
    "CashFlow",
    "SpotPoint",
    "add_months",
    "actual_days",
    "bootstrap_spot_rates",
    "discount_factor",
    "fit_nelson_siegel",
    "forward_rate",
    "forward_rates",
    "interpolate_spot",
    "nelson_siegel_yield",
    "normalise_day_count",
    "price_cash_flows",
    "thirty_360_us_days",
    "year_fraction_30_360",
    "zero_coupon_duration",
    "zero_coupon_price",
    "zero_coupon_yield",
]

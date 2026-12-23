"""Command-line interface for bond-calc.

Rates on the command line are given in **percent** (``--coupon 5`` means
5% per year, ``--yield 6`` means 6%); prices are in currency units for
the stated face value.  Dates are ISO ``YYYY-MM-DD``.

Subcommands: ``price``, ``ytm``, ``analyze`` (alias ``duration``),
``schedule``, ``curve``, ``compare``.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from .bond import Bond, add_months
from .curve import (
    bootstrap_spot_rates,
    fit_nelson_siegel,
    forward_rates,
    interpolate_spot,
    nelson_siegel_yield,
)


def _money(x: float) -> str:
    return f"{x:,.2f}"


def _pct(x: float) -> str:
    return f"{x * 100:.4f}%"


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid date {value!r}; expected YYYY-MM-DD"
        ) from None


def _add_bond_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--face", type=float, default=1000.0,
                   help="face (par) value, default 1000")
    p.add_argument("--coupon", type=float, required=True,
                   help="annual coupon rate in percent, e.g. 5 for 5%%")
    p.add_argument("--freq", type=int, default=2, choices=(1, 2, 4, 12),
                   help="coupon payments per year: 1, 2, 4 or 12 (default 2)")
    p.add_argument("--settlement", type=_parse_date, default=date.today(),
                   help="settlement date YYYY-MM-DD (default: today)")
    p.add_argument("--maturity", type=_parse_date, default=None,
                   help="maturity date YYYY-MM-DD (default: settlement + 10 years)")
    p.add_argument("--day-count", default="30/360",
                   choices=("30/360", "actual/actual"),
                   help="day-count convention (default 30/360)")


def _bond_from_args(args: argparse.Namespace) -> Bond:
    maturity = args.maturity or add_months(args.settlement, 120)
    return Bond(
        face=args.face,
        coupon_rate=args.coupon / 100.0,
        freq=args.freq,
        maturity=maturity,
        settlement=args.settlement,
        day_count=args.day_count,
    )


def _bond_header(bond: Bond) -> str:
    return (
        f"Bond: face {_money(bond.face)}, coupon {_pct(bond.coupon_rate)} "
        f"x{bond.freq}/yr, settlement {bond.settlement.isoformat()}, "
        f"maturity {bond.maturity.isoformat()}, day-count {bond.day_count}"
    )


def cmd_price(args: argparse.Namespace) -> int:
    bond = _bond_from_args(args)
    y = args.yield_rate / 100.0
    a = bond.analyze(y)
    print(_bond_header(bond))
    print(f"Yield to maturity : {_pct(y)}")
    print(f"Clean price       : {_money(a['clean_price'])}")
    print(f"Accrued interest  : {_money(a['accrued_interest'])}")
    print(f"Dirty (invoice)   : {_money(a['dirty_price'])}")
    print(f"Current yield     : {_pct(a['current_yield'])}")
    print(f"Next coupon       : {a['next_coupon_date'].isoformat()} "
          f"({_money(bond.coupon_payment)})")
    return 0


def cmd_ytm(args: argparse.Namespace) -> int:
    bond = _bond_from_args(args)
    y = bond.ytm(args.price)
    print(_bond_header(bond))
    print(f"Clean price       : {_money(args.price)}")
    print(f"Accrued interest  : {_money(bond.accrued_interest())}")
    print(f"Dirty (invoice)   : {_money(args.price + bond.accrued_interest())}")
    print(f"Yield to maturity : {_pct(y)}")
    print(f"Current yield     : {_pct(bond.current_yield(clean_price=args.price))}")
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    bond = _bond_from_args(args)
    y = args.yield_rate / 100.0
    a = bond.analyze(y)
    print(_bond_header(bond))
    print(f"Yield to maturity : {_pct(y)}")
    print(f"Clean price       : {_money(a['clean_price'])}")
    print(f"Accrued interest  : {_money(a['accrued_interest'])}")
    print(f"Dirty (invoice)   : {_money(a['dirty_price'])}")
    print(f"Current yield     : {_pct(a['current_yield'])}")
    print(f"Macaulay duration : {a['macaulay_duration']:.4f} years")
    print(f"Modified duration : {a['modified_duration']:.4f}")
    print(f"Convexity         : {a['convexity']:.4f}")
    print(f"DV01 / PV01       : {_money(a['dv01'])} per 1 bp")
    dy = args.shift_bp / 10000.0
    if dy != 0:
        est_change = bond.estimate_price_change(y, dy)
        exact_dirty = bond.dirty_price(y + dy)
        exact_change = exact_dirty - a["dirty_price"]
        print(f"Yield shift       : {args.shift_bp:+.1f} bp -> {_pct(y + dy)}")
        print(f"  estimated change (duration+convexity): {_money(est_change)} "
              f"-> dirty {_money(a['dirty_price'] + est_change)}")
        print(f"  exact change (repricing)             : {_money(exact_change)} "
              f"-> dirty {_money(exact_dirty)}")
    return 0


def cmd_schedule(args: argparse.Namespace) -> int:
    bond = _bond_from_args(args)
    print(_bond_header(bond))
    print(f"Previous coupon   : {bond.previous_coupon_date().isoformat()}")
    print(f"Accrued interest  : {_money(bond.accrued_interest())}")
    print()
    print(f"{'#':>3}  {'payment date':<12}  {'coupon':>10}  {'principal':>10}  {'total':>10}")
    total = 0.0
    for i, cf in enumerate(bond.cash_flows(), start=1):
        total += cf.amount
        print(f"{i:>3}  {cf.payment_date.isoformat():<12}  "
              f"{_money(cf.coupon):>10}  {_money(cf.principal):>10}  "
              f"{_money(cf.amount):>10}")
    print(f"{'':>3}  {'TOTAL':<12}  {'':>10}  {'':>10}  {_money(total):>10}")
    return 0


def cmd_curve(args: argparse.Namespace) -> int:
    try:
        par = [float(v) for v in args.par_yields.split(",") if v.strip()]
    except ValueError:
        raise ValueError(
            f"--par-yields must be comma-separated percents, got {args.par_yields!r}"
        ) from None
    if not par:
        raise ValueError("--par-yields must contain at least one yield")
    spots = bootstrap_spot_rates([(i + 1, p / 100.0) for i, p in enumerate(par)])
    forwards = forward_rates(spots)
    print("Bootstrapped spot curve (annual coupons, par = 100)")
    print(f"{'maturity':>8}  {'par yield':>10}  {'spot rate':>10}  "
          f"{'discount f.':>11}  {'1y forward':>10}")
    for (mat, p), spot, (_, _, fwd) in zip(enumerate(par, start=1), spots, forwards):
        print(f"{mat:>7}y  {_pct(p / 100.0):>10}  {_pct(spot.spot_rate):>10}  "
              f"{spot.discount_factor:>11.6f}  {_pct(fwd):>10}")
    if args.interpolate is not None:
        print(f"Interpolated spot at {args.interpolate:g}y: "
              f"{_pct(interpolate_spot(spots, args.interpolate))} "
              "(linear in spot rate, flat outside range)")
    if args.nelson_siegel:
        if len(spots) < 4:
            raise ValueError("Nelson-Siegel fit needs at least 4 par yields")
        fit = fit_nelson_siegel([(s.maturity_years, s.spot_rate) for s in spots])
        print(f"Nelson-Siegel fit : beta0={fit['beta0']:.4f} beta1={fit['beta1']:.4f} "
              f"beta2={fit['beta2']:.4f} tau={fit['tau']:.2f} "
              f"(SSE={fit['sse']:.3e})")
        for s in spots:
            fitted = nelson_siegel_yield(
                s.maturity_years, fit["beta0"], fit["beta1"], fit["beta2"], fit["tau"]
            )
            print(f"  {s.maturity_years:>4.0f}y spot {_pct(s.spot_rate)} "
                  f"vs NS fitted {_pct(fitted)}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    specs = args.bond or ["5,6,10,1", "5,4,10,1", "3,3,5,2", "0,4,10,1"]
    settlement = args.settlement
    rows = []
    for spec in specs:
        parts = [p.strip() for p in spec.split(",")]
        if len(parts) not in (3, 4):
            raise ValueError(
                "--bond must be 'coupon%,yield%,years[,freq]', "
                f"got {spec!r}"
            )
        try:
            coupon, yld, years = float(parts[0]), float(parts[1]), float(parts[2])
            freq = int(parts[3]) if len(parts) == 4 else 1
        except ValueError:
            raise ValueError(f"invalid --bond spec {spec!r}") from None
        months = round(years * 12)
        if months <= 0:
            raise ValueError(f"years must be > 0 in --bond spec {spec!r}")
        bond = Bond(face=args.face, coupon_rate=coupon / 100.0, freq=freq,
                    maturity=add_months(settlement, months),
                    settlement=settlement, day_count=args.day_count)
        a = bond.analyze(yld / 100.0)
        rows.append((coupon, yld, years, freq, a))
    print(f"Bond comparison (face {_money(args.face)}, settlement "
          f"{settlement.isoformat()}, day-count {args.day_count})")
    print(f"{'coupon':>7} {'yield':>7} {'years':>6} {'freq':>5} "
          f"{'clean':>10} {'current y.':>10} {'MacDur':>8} {'ModDur':>8} "
          f"{'convexity':>10} {'DV01':>8}")
    for coupon, yld, years, freq, a in rows:
        print(f"{coupon:>6.2f}% {yld:>6.2f}% {years:>6g} {freq:>5} "
              f"{_money(a['clean_price']):>10} {_pct(a['current_yield']):>10} "
              f"{a['macaulay_duration']:>8.4f} {a['modified_duration']:>8.4f} "
              f"{a['convexity']:>10.4f} {_money(a['dv01']):>8}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bond-calc",
        description="Bond pricing & yield analytics "
                    "(rates in percent, prices in currency units).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("price", help="clean/dirty price from yield")
    _add_bond_args(p)
    p.add_argument("--yield", dest="yield_rate", type=float, required=True,
                   help="yield to maturity in percent, e.g. 6 for 6%%")
    p.set_defaults(func=cmd_price)

    p = sub.add_parser("ytm", help="yield to maturity from clean price")
    _add_bond_args(p)
    p.add_argument("--price", type=float, required=True,
                   help="clean price in currency units")
    p.set_defaults(func=cmd_ytm)

    p = sub.add_parser("analyze", aliases=["duration"],
                       help="price + duration/convexity/DV01 analytics")
    _add_bond_args(p)
    p.add_argument("--yield", dest="yield_rate", type=float, required=True,
                   help="yield to maturity in percent")
    p.add_argument("--shift-bp", type=float, default=0.0,
                   help="also show duration+convexity estimate vs exact "
                        "repricing for this yield shift in basis points")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("schedule", help="remaining cash-flow schedule")
    _add_bond_args(p)
    p.set_defaults(func=cmd_schedule)

    p = sub.add_parser("curve", help="bootstrap spot rates from par yields")
    p.add_argument("--par-yields", required=True,
                   help="comma-separated annual par yields in percent for "
                        "1y,2y,3y,... e.g. '2,2.5,3,3.2'")
    p.add_argument("--interpolate", type=float, default=None,
                   help="also show the interpolated spot rate at this tenor (years)")
    p.add_argument("--nelson-siegel", action="store_true",
                   help="also fit a Nelson-Siegel curve to the spot rates")
    p.set_defaults(func=cmd_curve)

    p = sub.add_parser("compare", help="compare several bonds in a table")
    p.add_argument("--bond", action="append", default=None,
                   help="'coupon%,yield%,years[,freq]' — repeat for each bond; "
                        "a default set is shown if omitted")
    p.add_argument("--face", type=float, default=1000.0)
    p.add_argument("--settlement", type=_parse_date, default=date(2026, 1, 1),
                   help="settlement date YYYY-MM-DD (default 2026-01-01)")
    p.add_argument("--day-count", default="30/360",
                   choices=("30/360", "actual/actual"))
    p.set_defaults(func=cmd_compare)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

# bond-calc

Bond pricing & yield analytics CLI in pure Python (standard library only —
no numpy, no dependencies). Prices fixed-rate coupon bonds between coupon
dates, solves yield to maturity, computes duration / convexity / DV01,
bootstraps a spot curve from par yields, derives forward rates, and fits a
Nelson–Siegel curve.

## Quick start

```bash
# 10-year 5% annual-coupon bond, face 1000, at a 6% yield
python3 -m bond_calc price --coupon 5 --yield 6 --freq 1 \
    --settlement 2026-01-01 --maturity 2036-01-01
```

```
Bond: face 1,000.00, coupon 5.0000% x1/yr, settlement 2026-01-01, maturity 2036-01-01, day-count 30/360
Yield to maturity : 6.0000%
Clean price       : 926.40
Accrued interest  : 0.00
Dirty (invoice)   : 926.40
Current yield     : 5.3972%
Next coupon       : 2027-01-01 (50.00)
```

Rates on the CLI are in **percent** (`--coupon 5` = 5%/yr); prices are in
currency units for the given `--face` (default 1000). Dates are
`YYYY-MM-DD`; `--settlement` defaults to today and `--maturity` to
settlement + 10 years. `--freq` is coupon payments per year: 1, 2, 4 or 12.
`--day-count` is `30/360` (default) or `actual/actual`.

## Commands

| Command | What it does |
|---|---|
| `price --coupon C --yield Y` | Clean/dirty price + accrued + current yield from a yield |
| `ytm --coupon C --price P` | Yield to maturity implied by a clean price |
| `analyze --coupon C --yield Y [--shift-bp B]` | Price + Macaulay/modified duration, convexity, DV01; with `--shift-bp`, duration+convexity estimate vs exact repricing |
| `duration ...` | Alias for `analyze` |
| `schedule --coupon C` | Remaining cash-flow schedule with accrued interest |
| `curve --par-yields 2,2.5,3,...` | Bootstrap spot rates + 1y forwards; `--interpolate T`, `--nelson-siegel` |
| `compare [--bond coupon%,yield%,years[,freq]]...` | Side-by-side bond comparison table |

## Examples (verified output)

Yield from price — the inverse of the first example:

```bash
python3 -m bond_calc ytm --coupon 5 --price 926.40 --freq 1 \
    --settlement 2026-01-01 --maturity 2036-01-01
# Yield to maturity : 6.0000%
```

Risk analytics with a +100 bp shock (duration+convexity estimate −66.75 vs
exact repricing −66.87 — convexity captures most of the curvature):

```bash
python3 -m bond_calc analyze --coupon 5 --yield 6 --freq 1 \
    --settlement 2026-01-01 --maturity 2036-01-01 --shift-bp 100
```

```
Clean price       : 926.40
Current yield     : 5.3972%
Macaulay duration : 8.0225 years
Modified duration : 7.5684
Convexity         : 72.5693
DV01 / PV01       : 0.70 per 1 bp
Yield shift       : +100.0 bp -> 7.0000%
  estimated change (duration+convexity): -66.75 -> dirty 859.65
  exact change (repricing)             : -66.87 -> dirty 859.53
```

Bootstrapping a spot curve from annual par yields:

```bash
python3 -m bond_calc curve --par-yields 2,2.5,3,3.2,3.5 --interpolate 2.5
```

```
maturity   par yield   spot rate  discount f.  1y forward
      1y     2.0000%     2.0000%     0.980392     2.0000%
      2y     2.5000%     2.5063%     0.951698     3.0151%
      3y     3.0000%     3.0204%     0.914599     4.0562%
      4y     3.2000%     3.2263%     0.880723     3.8464%
      5y     3.5000%     3.5452%     0.840136     4.8310%
Interpolated spot at 2.5y: 2.7633% (linear in spot rate, flat outside range)
```

Comparing bonds (settlement on a coupon date, face 1000):

```bash
python3 -m bond_calc compare
```

```
 coupon   yield  years  freq      clean current y.   MacDur   ModDur  convexity     DV01
  5.00%   6.00%     10     1     926.40    5.3972%   8.0225   7.5684    72.5693     0.70
  5.00%   4.00%     10     1   1,081.11    4.6249%   8.1909   7.8759    77.4820     0.85
  3.00%   3.00%      5     2   1,000.00    3.0000%   4.6803   4.6111    24.4284     0.46
  0.00%   4.00%     10     1     675.56    0.0000%  10.0000   9.6154  101.7012     0.65
```

Between coupon dates (semiannual, settlement mid-period): accrued is half
the 25.00 coupon under 30/360.

```bash
python3 -m bond_calc schedule --coupon 5 --freq 2 \
    --settlement 2026-04-15 --maturity 2028-01-15
# Previous coupon 2026-01-15, accrued 12.50, 4 payments, last = 1,025.00
```

## Formulas

Notation: face `F`, annual coupon rate `c`, payments per year `m`,
coupon per period `C = F·c/m`, annual yield `y` compounded `m` times a
year, remaining cash flows `CF_i` (`i = 0` is the next coupon; the last
includes principal).

**Schedule.** Coupon dates are generated backwards from maturity in steps
of `12/m` months (month-end clamped, computed from maturity each time so
clamping never drifts: 31 Aug → 28 Feb → 31 Aug). Settlement on a coupon
date means that coupon is not received and accrued is zero.

**Fractional first period.** Let `w ∈ (0, 1]` be the fraction of the
current coupon period remaining at settlement, measured by the chosen
day-count (below). Then

```
dirty (invoice) price = Σ_i CF_i / (1 + y/m)^(w+i)
accrued interest      = C · (1 − w)
clean (quoted) price  = dirty − accrued
```

Defining accrued via `w` keeps `dirty = clean + accrued` exact and equals
the textbook `C · days(prev, settlement)/days(prev, next)` in all regular
cases.

**Current yield** = `F·c / clean price`.

**Yield to maturity** solves `dirty(y) = clean + accrued` by bisection on
an expanding bracket, then guarded Newton refinement
(`dDirty/dy = −D_mod · dirty`). Negative yields are supported down to
`y > −m`: a price above the undiscounted sum of cash flows implies a
negative YTM rather than an error. `y ≤ −m` is rejected as an input
because `1 + y/m ≤ 0` makes discounting undefined.

**Duration / convexity / DV01** (times `t_i = (w+i)/m` years, `PV_i` the
present value of `CF_i`):

```
Macaulay duration  D     = Σ t_i·PV_i / dirty
modified duration  D_mod = D / (1 + y/m)
convexity          Cvx   = Σ PV_i·(w+i)(w+i+1) / (m²·(1+y/m)²·dirty)
DV01 (= PV01)            = D_mod · dirty · 0.0001
price-change estimate    ΔP ≈ −D_mod·P·Δy + ½·Cvx·P·Δy²
```

DV01 uses the dirty price; since accrued doesn't depend on yield, the
clean price moves by the same amount.

**Zero-coupon bonds:** `P = F/(1+y/m)^(m·t)`,
`y = m·((F/P)^(1/(m·t)) − 1)`, Macaulay duration `= t`.

**Bootstrapping.** From annual par yields (price 100, face 100, maturities
1…n years), spot rates are recovered sequentially. For maturity `n` with
coupon `C = 100·par_n`:

```
s_n = ((100 + C) / (100 − Σ_{i<n} C/(1+s_i)^i))^(1/n) − 1
```

Repricing each par bond on the bootstrapped spots returns exactly 100
(verified in tests).

**Forward rates:** `f(a,b) = ((1+s_b)^b / (1+s_a)^a)^(1/(b−a)) − 1`.
Spot interpolation is **linear in the spot rate**, flat outside the
bootstrapped range.

**Nelson–Siegel:** `y(t) = β0 + β1·(1−e^(−t/τ))/(t/τ) +
β2·((1−e^(−t/τ))/(t/τ) − e^(−t/τ))`, fitted by scanning τ and solving the
linear least-squares problem for `(β0, β1, β2)` exactly.

## Day-count conventions (exactly as implemented)

- **`30/360` (US/NASD):** `days = 360(Y2−Y1) + 30(M2−M1) + (D2′−D1′)`,
  where `D1′ = min(D1, 30)`, `D2′ = min(D2, 30)` if `D1′ = 30` else `D2`;
  a start date on the last day of February counts as day 30 (and so does
  the end date if both are February month-ends). Then
  `w = days30(settlement, next) / (360/m)`. This is the US corporate/
  municipal convention, *not* European 30E/360.
- **`actual/actual` (ICMA-style, simplified):**
  `w = actual days(settlement, next) / actual days(prev, next)`, accrued
  `= C · actual days(prev, settlement) / actual days(prev, next)`.
  Simplification: schedules here are always regular (generated backwards
  from maturity), so the quasi-coupon splitting full ICMA rules require
  for odd first/last periods never arises.

Example: semiannual 5% on face 1000, prev coupon 15 Jan 2026, settlement
15 Apr 2026, next 15 Jul 2026 → accrued **12.50** under 30/360
(90/180 of the 25.00 coupon) and **12.43** under actual/actual
(90/181 × 25.00).

## Textbook checks

- Par bond: 10y, 5% annual coupon, yield 5% → clean price **1000.00**.
- Discount bond: same bond at 6% yield →
  `50·a-angle-10@6% + 1000/1.06^10 = 368.00 + 558.39 = ` **926.40**.
- Premium bond: same bond at 4% yield → **1081.11**.
- Zero-coupon: face 1000, 4%, 10y → **675.56**; Macaulay duration **10.0**.
- Par-bond Macaulay duration (annual): `(1+y)/y · (1 − (1+y)^−n)` =
  `1.05/0.05 · (1 − 1.05^−10)` = **8.1078 years** — matches the code.

## Python API

Rates in the API are decimals (`0.05` = 5%):

```python
from datetime import date
from bond_calc import Bond, bootstrap_spot_rates, forward_rate

bond = Bond(face=1000, coupon_rate=0.05, freq=2,
            settlement=date(2026, 4, 15), maturity=date(2031, 1, 15))
bond.clean_price(0.06)        # clean price at 6% yield
bond.accrued_interest()       # accrued owed to seller
bond.ytm(950.0)               # yield implied by a clean price of 950
bond.analyze(0.06)            # dict: prices, durations, convexity, DV01...

spots = bootstrap_spot_rates([(1, 0.02), (2, 0.025), (3, 0.03)])
forward_rate(spots, 1, 2)     # 1y forward starting in 1 year
```

## Project layout

```
bond_calc/
  bond.py      Bond, cash-flow schedule, pricing, YTM, duration/convexity,
               zero-coupon helpers
  curve.py     bootstrapping, forwards, interpolation, Nelson–Siegel
  daycount.py  30/360 US and actual/actual (ICMA-style) conventions
  cli.py       argparse CLI (price/ytm/analyze/schedule/curve/compare)
  __main__.py  python -m bond_calc
tests/         unittest suite (75 tests)
```

## Running tests

```bash
python3 -m unittest discover -s tests -v
```

## Limitations

- Fixed-rate, option-free bonds only: no calls/puts, floaters, sinking
  funds, credit spreads, or tax effects.
- Regular coupon schedules only (no odd first/last coupon, no ex-dividend
  period); settlement is taken as given (no T+n business-day calendar).
- Bootstrapping assumes annual-coupon par bonds at consecutive integer
  maturities; interpolation is linear in spot rates (forwards can look
  jagged). Nelson–Siegel τ is found on a coarse multiplicative grid.
- Yields are nominal with periodic compounding (`freq` times/year);
  no continuous-compounding or bond-equivalent-yield conversions.

## License

MIT — see [LICENSE](LICENSE).

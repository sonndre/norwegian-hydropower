"""Independent rational sales certificates for the 96-quarter continuous ramp pilot."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from math import isfinite

import numpy as np
from scipy.optimize import linprog

from .verify import VerificationError

N = 96
GAP = Fraction(1, 10_000)


@dataclass(frozen=True)
class Bounds:
    forecast_lower: Fraction
    forecast_upper: Fraction
    hindsight_lower: Fraction
    hindsight_upper: Fraction
    realized_lower: Fraction
    realized_upper: Fraction
    witness_realized: Fraction
    initial_forecast_gap: Fraction
    initial_hindsight_gap: Fraction


def _witness(mw, rate):
    """Mix slightly with flat, then verify the resulting path exactly at every extremum."""
    if len(mw) != N + 1 or not all(type(p) is not bool and isfinite(p) for p in mw):
        raise VerificationError("expected 97 finite boundary powers")
    x = [Fraction(str(p)) - 4 for p in mw]
    if max(abs(x[0]), abs(x[-1])) > Fraction(1, 10**8):
        raise VerificationError("pilot endpoint powers must be 4 MW")
    x[0] = x[-1] = Fraction(0)
    if abs(sum(x)) > Fraction(1, 10**7):
        raise VerificationError("witness energy drift exceeds tolerance")
    x[N // 2] -= sum(x)
    x = [v * (1 - Fraction(1, 10**9)) for v in x]
    if min(x) < -4 or max(x) > 6:
        raise VerificationError("witness violates turbine limits")
    stock = Fraction(16)
    for i, (a, b) in enumerate(pairwise(x)):
        if 4 * abs(a - b) > rate:
            raise VerificationError(f"ramp violation at quarter {i}")
        if a * b < 0:
            u = a / (a - b)
            if not 0 <= stock - u * a / 8 <= 32:
                raise VerificationError(f"interior stock violation at quarter {i}")
        stock -= (a + b) / 8
        if not 0 <= stock <= 32:
            raise VerificationError(f"stock violation after quarter {i}")
    if stock != 16:
        raise VerificationError("witness did not finish at 16 MWh")
    return x[1:-1]


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def _negative(row):
    return [-v for v in row]


class _Outer:
    """Relax continuous storage to selected times. Variables are 95 deviations from 4 MW."""

    def __init__(self, rate, *paths):
        self.rows, self.rhs = [], []
        self._matrix = []
        self._both([1] * (N - 1), 0)  # fixed final stock
        for i in range(N):
            row = [0] * (N + 1)
            row[i], row[i + 1] = 1, -1
            self._both(row[1:-1], Fraction(rate, 4))
        for i in range(N):
            for j in range(1, 5):
                self._stock(i, Fraction(j, 4))
        for path in paths:
            self._refine(path)

    def _both(self, row, bound):
        self.rows.extend((row, _negative(row)))
        self.rhs.extend((bound, bound))

    def _stock(self, i, u):
        # Integral of the deviation through fraction u of quarter i.
        row = [Fraction(1, 4)] * i + [0] * (N + 1 - i)
        row[i] = Fraction(1, 8) + (u - u * u / 2) / 4
        row[i + 1] = u * u / 8
        self._both(row[1:-1], 16)

    def _refine(self, path):
        for i, (a, b) in enumerate(pairwise([0, *path, 0])):
            if a * b < 0:
                # Any fixed rational fraction gives a valid cut, even after rounding.
                self._stock(i, round(a / (a - b), 5))

    def _solve(self, target):
        # Rows only accumulate. Convert each rational row to floats just once for HiGHS.
        try:
            for row in self.rows[len(self._matrix) :]:
                self._matrix.append(list(map(float, row)))
            result = linprog(
                np.asarray(target, dtype=float),
                A_ub=self._matrix,
                b_ub=np.asarray(self.rhs, dtype=float),
                bounds=(-4, 6),
                method="highs",
                options={"primal_feasibility_tolerance": 1e-9},
            )
        except (ValueError, ArithmeticError, RuntimeError) as exc:
            raise VerificationError("ramp relaxation failed") from exc
        if not result.success or result.status != 0:
            raise VerificationError(f"ramp relaxation failed: {result.message}")
        if np.shape(result.x) != (N - 1,) or not np.isfinite(result.x).all():
            raise VerificationError("invalid ramp relaxation point")
        return result

    def lower(self, target):
        """Price each inequality with nonpositive multipliers, then bound the residual."""
        for step in range(3):
            result = self._solve(target)
            point = [Fraction(str(float(v))) for v in result.x]
            if step < 2:
                self._refine(point)

        # Do not append further cuts until the dual has priced exactly the rows it saw.
        mu = getattr(getattr(result, "ineqlin", None), "marginals", None)
        if np.shape(mu) != (len(self.rows),) or not np.isfinite(mu).all():
            raise VerificationError("invalid ramp relaxation multipliers")
        residual = list(target)
        value = Fraction(0)
        for price, row, limit in zip(mu, self.rows, self.rhs, strict=True):
            if price < 0:
                weight = Fraction(str(float(price)))
                value += weight * limit
                for i, a in enumerate(row):
                    if a:
                        residual[i] -= weight * a
        # For feasible x, mu*A*x >= mu*b. The box bounds the unpriced coefficients.
        value += sum(min(-4 * c, 6 * c) for c in residual)
        if abs(_dot(target, point) - value) > GAP:
            raise VerificationError("ramp relaxation dual gap exceeds 0.0001 EUR")
        self._refine(point)
        return value


def certify(
    rate: int,
    forecast_mw: tuple[float, ...],
    hindsight_mw: tuple[float, ...],
    forecast_prices: tuple[Fraction, ...],
    actual_prices: tuple[Fraction, ...],
    *,
    refine: bool = False,
) -> Bounds:
    """Enclose both optima and the realized sales of every forecast-optimal path."""
    if type(rate) is not int or rate < 0:
        raise VerificationError("expected a nonnegative integer ramp rate")
    for prices in (forecast_prices, actual_prices):
        if len(prices) != N or not all(isinstance(p, Fraction) for p in prices):
            raise VerificationError("expected 96 exact rational prices")

    forecast = _witness(forecast_mw, rate)
    hindsight = _witness(hindsight_mw, rate)
    # Flat generation delivers 1 MWh each quarter. Each interior deviation contributes
    # one eighth of its MW to each of the two adjacent quarters, in MWh.
    f = [(a + b) / 8 for a, b in pairwise(forecast_prices)]
    d = [(a + b) / 8 for a, b in pairwise(actual_prices)]
    flat_f, flat_d = sum(forecast_prices), sum(actual_prices)
    outer = _Outer(rate, forecast, hindsight)
    floor = _dot(forecast, f)
    f_low, f_high = flat_f + floor, flat_f - outer.lower(_negative(f))
    d_low, d_high = flat_d + _dot(hindsight, d), flat_d - outer.lower(_negative(d))
    initial_f, initial_d = f_high - f_low, d_high - d_low
    if min(initial_f, initial_d) < 0:
        raise VerificationError("upper bound below a feasible ramp witness")
    # The original pilot uses one pass. In the six-week check we allow exactly
    # one further pass on an unresolved objective. The previous solves have
    # added valid cuts at more crossing times. Neither witness changes.
    if refine and initial_f > GAP:
        f_high = min(f_high, flat_f - outer.lower(_negative(f)))
    if refine and initial_d > GAP:
        d_high = min(d_high, flat_d - outer.lower(_negative(d)))
    if not (0 <= f_high - f_low <= GAP and 0 <= d_high - d_low <= GAP):
        raise VerificationError(
            f"uncertified ramp optimum: forecast gap {float(f_high - f_low):.12g}, "
            f"hindsight gap {float(d_high - d_low):.12g} EUR (limit 0.0001)"
        )

    # Retain a superset of forecast optima. Its realized range may be wide under ties.
    outer.rows.append(_negative(f))
    outer.rhs.append(-floor)
    low, high = flat_d + outer.lower(d), flat_d - outer.lower(_negative(d))
    realized = flat_d + _dot(forecast, d)
    if not low <= realized <= high:
        raise VerificationError("realized witness outside ramp bounds")
    return Bounds(f_low, f_high, d_low, d_high, low, high, realized, initial_f, initial_d)

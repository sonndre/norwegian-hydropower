"""Daily regularization selection with exactly 112 days of prior information."""

from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from functools import lru_cache

import numpy as np
from scipy.linalg import solve

from hydropower.forecast import DAY, Profile, grid
from hydropower.prices import OSLO

TRAIN = 84
VALIDATE = 21
LAGS = (1, 2, 7)
NEED = TRAIN + max(LAGS) + VALIDATE
PENALTIES = ("0.01", "0.1", "1", "10")


@dataclass(frozen=True)
class Selection:
    forecast: Profile
    penalty: str
    losses: tuple[Fraction, ...]


@lru_cache(maxsize=180)
def civil(day):
    return tuple(t.astimezone(OSLO).hour for t in grid(day, 1))


@lru_cache(maxsize=180)
def canonical(profile: Profile) -> tuple[int, ...]:
    """Encode one previously observed day into 24 features, never a cash ledger."""
    if profile.frequency != 1:
        raise ValueError("Ridge requires hourly inputs")
    values = [[] for _ in range(24)]
    for hour, tick in zip(civil(profile.day), profile.ticks, strict=True):
        values[hour].append(tick)
    if not values[2]:
        values[2] = [values[1][0], values[3][0]]
    return tuple(round(Fraction(sum(v), len(v))) for v in values)


def predict(x, y, row, penalty):
    """Fit all 24 outputs in one positive-definite solve."""
    if penalty not in PENALTIES:
        raise ValueError("unexpected regularization parameter")
    scale = x.std(axis=0)
    scale[scale == 0] = 1
    mean = x.mean(axis=0)
    z = (x - mean) / scale
    level = y.mean(axis=0)
    lhs = z.T @ z + len(x) * float(penalty) * np.eye(x.shape[1])
    rhs = z.T @ (y - level)
    slopes = solve(lhs, rhs, assume_a="pos")
    residual = np.linalg.norm(lhs @ slopes - rhs, ord=np.inf)
    if residual > 1e-10 * max(1, np.linalg.norm(rhs, ord=np.inf)):
        raise ArithmeticError("ridge normal equations failed residual check")
    fitted = level + ((row - mean) / scale) @ slopes
    if not np.isfinite(fitted).all():
        raise ArithmeticError("nonfinite forecast")
    return tuple(round(float(v)) for v in fitted)


@lru_cache(maxsize=32)
def predictions(day, past):
    if len(past) != TRAIN + max(LAGS) or any(
        p.day != day - (len(past) - i) * DAY for i, p in enumerate(past)
    ):
        raise ValueError("a fit requires 91 consecutive past dates")
    profiles = [canonical(p) for p in past]

    def features(i):
        weekday = (past[0].day + i * DAY).weekday()
        return [v for lag in LAGS for v in profiles[i - lag]] + [
            int(weekday == d) for d in range(7)
        ]

    x = np.asarray([features(i) for i in range(max(LAGS), len(past) + 1)], dtype=float)
    y = np.asarray(profiles[-TRAIN:], dtype=float)
    result = []
    for penalty in PENALTIES:
        hourly = predict(x[:-1], y, x[-1], penalty)
        result.append(tuple(hourly[h] for h in civil(day)))
    return tuple(result)


def centered_sse(predicted, observed):
    error = [p - a for p, a in zip(predicted, observed, strict=True)]
    return sum(e * e for e in error) - Fraction(sum(error) ** 2, len(error))


def select(day: date, past: tuple[Profile, ...]) -> Selection:
    if len(past) != NEED or any(
        p.frequency != 1 or p.day != day - (NEED - i) * DAY for i, p in enumerate(past)
    ):
        raise ValueError("expected 112 consecutive prior local days")
    losses = [Fraction() for _ in PENALTIES]
    width = TRAIN + max(LAGS)
    for i in range(VALIDATE):
        target = past[i + width]
        forecasts = predictions(target.day, past[i : i + width])
        for j, values in enumerate(forecasts):
            losses[j] += centered_sse(values, target.ticks)
    best = min(range(len(losses)), key=lambda j: (losses[j], -j))
    chosen = predictions(day, past[-width:])[best]
    return Selection(Profile(day, 1, chosen), PENALTIES[best], tuple(losses))

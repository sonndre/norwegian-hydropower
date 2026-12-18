"""Clock-aligned daily price profiles, in 0.0001 currency units per MWh."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from fractions import Fraction
from functools import lru_cache

from .prices import HOUR, OSLO, source_grid

TICKS = 10_000
DAY = timedelta(days=1)
WINDOW = 21


@lru_cache(maxsize=128)
def grid(day: date, frequency: int) -> tuple[datetime, ...]:
    if frequency not in (1, 4):
        raise ValueError("only hourly and quarter-hourly profiles are supported")
    return tuple(t + j * (HOUR / frequency) for t in source_grid(day) for j in range(frequency))


@dataclass(frozen=True)
class Profile:
    day: date
    frequency: int
    ticks: tuple[int, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.ticks, tuple) or any(type(p) is not int for p in self.ticks):
            raise ValueError("expected an immutable sequence of integer prices")
        if len(self.ticks) != len(grid(self.day, self.frequency)):
            raise ValueError(f"{self.day} has the wrong number of prices")


@dataclass(frozen=True)
class Forecast:
    daily: Profile
    weekly: Profile
    blend: Profile
    weight: Fraction


@lru_cache(maxsize=128)
def _clock(profile: Profile) -> dict[tuple[int, int], int]:
    slots = {}
    for t, p in zip(grid(profile.day, profile.frequency), profile.ticks, strict=True):
        local = t.astimezone(OSLO)
        key = local.hour, local.minute
        if key in slots:
            p = round(Fraction(slots[key] + p, 2))
        slots[key] = p
    return slots


def lag(day: date, history: dict[date, Profile], days: int) -> Profile:
    if days not in (1, 2, 7):
        raise ValueError("expected a one-day, two-day or seven-day lag")
    prior = day - days * DAY
    source = history[prior]
    if source.day != prior:
        raise ValueError("mislabeled historical day")
    slots = _clock(source)
    prices = []
    for t in grid(day, source.frequency):
        local = t.astimezone(OSLO)
        key = local.hour, local.minute
        if key in slots:
            prices.append(slots[key])
        else:
            if prior - 7 * DAY not in history:
                raise ValueError(f"missing spring fallback on {prior - 7 * DAY}")
            extra = history[prior - 7 * DAY]
            if extra.day != prior - 7 * DAY or extra.frequency != source.frequency:
                raise ValueError("invalid spring fallback")
            prices.append(_clock(extra)[key])
    return Profile(day, source.frequency, tuple(prices))


@lru_cache(maxsize=64)
def _moments(daily: Profile, weekly: Profile, observed: Profile) -> tuple[Fraction, Fraction]:
    """Within-day cross product and sum of squares, exactly even on 23/25-hour days."""
    x = [p - w for p, w in zip(daily.ticks, weekly.ticks, strict=True)]
    y = [p - w for p, w in zip(observed.ticks, weekly.ticks, strict=True)]
    xy = sum(a * b for a, b in zip(x, y, strict=True)) - Fraction(sum(x) * sum(y), len(x))
    xx = sum(a * a for a in x) - Fraction(sum(x) ** 2, len(x))
    return xy, xx


def blend(recent: Profile, weekly: Profile, weight: Fraction) -> Profile:
    """Use the same exact weighting and rounding on each forecast horizon."""
    if (recent.day, recent.frequency) != (weekly.day, weekly.frequency) or not 0 <= weight <= 1:
        raise ValueError("blend requires aligned inputs and a weight between zero and one")
    mixed = tuple(
        round(w + weight * (p - w)) for p, w in zip(recent.ticks, weekly.ticks, strict=True)
    )
    return Profile(recent.day, recent.frequency, mixed)


def issue(day: date, past: tuple[Profile, ...]) -> Forecast:
    """Allow up to 21 + 14 days for the oldest training day's spring fallback."""
    if not 31 <= len(past) <= 35 or any(
        p.day != day - (len(past) - i) * DAY or p.frequency != past[0].frequency
        for i, p in enumerate(past)
    ):
        raise ValueError("need 31 to 35 consecutive prior days at one resolution")
    history = {p.day: p for p in past}
    cross = square = Fraction()
    for p in past[-WINDOW:]:
        xy, xx = _moments(lag(p.day, history, 1), lag(p.day, history, 7), p)
        cross += xy
        square += xx
    weight = min(Fraction(1), max(Fraction(0), cross / square)) if square else Fraction(1, 2)
    daily, weekly = lag(day, history, 1), lag(day, history, 7)
    return Forecast(daily, weekly, blend(daily, weekly, weight), weight)

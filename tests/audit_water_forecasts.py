"""Independently reconstruct NO3 price revisions and all scenario quotes."""

import csv
import json
import unittest
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
OSLO = ZoneInfo("Europe/Oslo")


@dataclass(frozen=True)
class WaterStudy:
    first: date
    last: date
    report: str
    history: str
    delivery: str

    @property
    def days(self):
        return tuple(self.first + i * DAY for i in range((self.last - self.first).days + 1))

    def records(self, name):
        path = ROOT / "build" / self.report / name
        with path.open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def rows(self, name, *keys):
        records = self.records(name)
        table = {tuple(r[k] for k in keys): r for r in records}
        if len(table) != len(records):
            raise ValueError(f"duplicate key in {name}")
        return table


SUMMER = WaterStudy(
    date(2024, 5, 1), date(2024, 8, 20), "water", "no3-transfer/day-ahead", "no3-water"
)
WINTER = WaterStudy(
    date(2024, 12, 16), date(2025, 3, 23), "winter", "no3-winter/history", "no3-winter/day-ahead"
)


def midnight(day):
    return datetime.combine(day, time.min, OSLO).astimezone(UTC)


def observations(study, day):
    folder = study.history if day < study.first else study.delivery
    raw = (ROOT / "data" / folder / f"{day}_NO3.json").read_bytes()
    start = midnight(day)
    hours = (midnight(day + DAY) - start) // HOUR
    ticks = {}
    for i, row in zip(range(hours), json.loads(raw, parse_float=Fraction), strict=True):
        t = start + i * HOUR
        quote = row["NOK_per_kWh"] * 10_000_000
        if (
            datetime.fromisoformat(row["time_start"]) != t
            or datetime.fromisoformat(row["time_end"]) != t + HOUR
            or int(quote) != quote
        ):
            raise ValueError(f"invalid NO3 quote at {t}")
        ticks[t.astimezone(OSLO).hour] = int(quote)
    return ticks


def issue(day, history):
    def lag(d, h):
        # For the missing 02:00 on 31 March only, use that hour one week earlier.
        return history[d][h] if h in history[d] else history[d - 7 * DAY][h]

    cross = square = Fraction()
    for i in range(1, 22):
        d = day - i * DAY
        n = len(history[d])
        sx = sy = sxy = sxx = 0
        for h, actual in history[d].items():
            weekly = lag(d - 7 * DAY, h)
            x, y = lag(d - DAY, h) - weekly, actual - weekly
            sx += x
            sy += y
            sxy += x * y
            sxx += x * x
        cross += Fraction(n * sxy - sx * sy, n)
        square += Fraction(n * sxx - sx * sx, n)
    w = min(1, max(0, cross / square)) if square else Fraction(1, 2)

    def mix(weekly):
        return [round(w * lag(day - DAY, h) + (1 - w) * lag(weekly, h)) for h in range(24)]

    return w, mix(day - 7 * DAY), mix(day - 6 * DAY)


class WaterForecasts(unittest.TestCase):
    def test_all_price_inputs(self):
        self.check_price_inputs(SUMMER)

    def test_winter_price_inputs(self):
        self.check_price_inputs(WINTER)

    def check_price_inputs(self, study):
        hourly = study.rows("hourly.csv", "day", "start_utc")
        scenarios = study.rows("scenarios.csv", "day", "origin", "hour")
        daily = study.rows("daily.csv", "day", "policy")
        warm_up = (study.first - i * DAY for i in range(49, 14, -1))
        history = {d: observations(study, d) for d in warm_up}
        revisions = []
        previous = None
        for i in range(-14, len(study.days)):
            day = study.first + i * DAY
            weight, today, tomorrow = issue(day, history)
            if previous is not None:
                revision = [a - b for a, b in zip(today, previous, strict=True)]
                revisions.append((str(day), revision))
            previous = tomorrow
            if day < study.first:
                history[day] = observations(study, day)
                continue

            for policy in ("fixed", "mean", "scenario"):
                row = daily.pop((str(day), policy))
                self.assertEqual(Fraction(row["weight"]), weight, day)
            slots = [
                hourly.pop((str(day), (midnight(day) + h * HOUR).isoformat())) for h in range(24)
            ]
            self.assertEqual([int(r["forecast_ticks"]) for r in slots], today, day)
            if day == study.last:
                self.assertTrue(all(r["tail_ticks"] == "" for r in slots))
            else:
                self.assertEqual([int(r["tail_ticks"]) for r in slots], tomorrow, day)
                for h in range(24):
                    recent = [(origin, v[h]) for origin, v in revisions[-14:]]
                    center = Fraction(sum(v for _, v in recent), 14)
                    for origin, value in recent:
                        key = str(day), origin, str(h)
                        expected = 14 * (tomorrow[h] + value - center)
                        self.assertEqual(int(scenarios.pop(key)["quote_x14"]), expected, key)

            # No delivery observation enters the check of its own forecasts.
            history[day] = observations(study, day)
            self.assertEqual(
                [int(r["actual_ticks"]) for r in slots], list(history[day].values()), day
            )
        self.assertFalse(hourly)
        self.assertFalse(scenarios)
        self.assertFalse(daily)

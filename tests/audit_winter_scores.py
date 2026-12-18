"""Score the next Blend issue independently of prices realized at delivery."""

import csv
import json
import unittest
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from tests.audit_water_lp import optimum

ROOT = Path(__file__).resolve().parents[1] / "build"
WINDOWS = {
    "summer": (ROOT / "water", date(2024, 5, 1), 112),
    "winter": (ROOT / "winter", date(2024, 12, 16), 98),
}
DAY = timedelta(days=1)
OSLO = ZoneInfo("Europe/Oslo")


def read(folder, name):
    with (folder / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def crps(quotes, updated):
    """Integrate the squared CDF difference over each gap between jumps.

    Quotes and updated are in fourteenths of a tick. Both CDFs take values
    in fourteenths, so the integral is exact in 1/14³ tick units.
    """
    ordered = sorted(quotes)
    jumps = sorted({updated, *ordered})
    return sum(
        (b - a) * (bisect_right(ordered, a) - 14 * (updated <= a)) ** 2 for a, b in pairwise(jumps)
    )


def forecast_scores(paths, point, updated):
    totals = [sum(path) for path in paths]
    observations = [14 * p for p in updated]
    total = sum(observations)
    raw = centered = score = error = 0
    for values, y, q in zip(zip(*paths, strict=True), observations, point, strict=True):
        if sum(values) != 196 * q:
            raise AssertionError("scenario average differs from point forecast")
        raw += min(values) <= y <= max(values)
        shapes = [24 * p - s for p, s in zip(values, totals, strict=True)]
        centered += min(shapes) <= 24 * y - total <= max(shapes)
        score += crps(values, y)
        error += abs(14 * q - y) // 14
    return {
        "level_hit": int(min(totals) <= total <= max(totals)),
        "hourly_hits": raw,
        "shape_hits": centered,
        "crps_x2744": score,
        "point_ticks": error,
    }


def decision(plan, today, updated):
    # Only the second forecast changes. Both alternatives use Scenario's
    # opening stock, their original target and a common terminal stock of 16.
    a, b = int(plan["closing_mwh"]), int(plan["mean_target_mwh"])
    delta = 0
    if a != b:
        opening = int(plan["opening_mwh"])
        first = np.asarray(today, dtype=np.int64)
        tail = [196 * np.asarray(updated, dtype=np.int64)]
        left = optimum(opening, first, tail, target=a)
        right = optimum(opening, first, tail, target=b)
        delta, remainder = divmod(left - right, 196)
        if remainder:
            raise AssertionError("expected whole tick cash for a single update")
    return {
        "scenario_target_mwh": a,
        "mean_target_mwh": b,
        "updated_delta_ticks": delta,
    }


class WinterScores(unittest.TestCase):
    def test_crps_at_and_beyond_support(self):
        # Half at -1 and half at +1 tick. A point forecast at the mean has
        # zero error at zero, while the distribution incurs half a tick.
        values = [-14, 14] * 7
        self.assertEqual(crps(values, 0), 2744 // 2)
        self.assertEqual(crps(values, -28), 3 * 2744 // 2)
        self.assertEqual(crps([42] * 14, 42), 0)
        self.assertEqual(crps([42] * 14, 70), 2 * 2744)

    def test_issued_updates_and_aggregates(self):
        rows = read(ROOT / "winter", "updates.csv")
        diagnostics = json.loads((ROOT / "winter/diagnostics.json").read_bytes())
        self.assertEqual(diagnostics.keys(), WINDOWS.keys())
        reported = {(r["window"], r["day"]): r for r in rows}
        self.assertEqual(len(reported), len(rows))
        for window, (folder, start, count) in WINDOWS.items():
            with self.subTest(window=window):
                days = [str(start + DAY * i) for i in range(count)]
                hours = read(folder, "hourly.csv")
                forecasts, point = defaultdict(list), defaultdict(list)
                self.assertEqual(len(hours), 24 * count)
                for i, row in enumerate(hours):
                    local = datetime.fromisoformat(row["start_utc"]).astimezone(OSLO)
                    day = days[i // 24]
                    self.assertEqual(
                        (str(local.date()), local.hour, row["day"]), (day, i % 24, day)
                    )
                    forecasts[day].append(int(row["forecast_ticks"]))
                    if day != days[-1]:
                        point[day].append(int(row["tail_ticks"]))

                paths = defaultdict(dict)
                branches = read(folder, "scenarios.csv")
                self.assertEqual(len(branches), 14 * 24 * (count - 1))
                for row in branches:
                    key = row["origin"], int(row["hour"])
                    paths[row["day"]][key] = int(row["quote_x14"])
                plans = {
                    r["day"]: r for r in read(folder, "daily.csv") if r["policy"] == "scenario"
                }
                checks = []
                for i, (day, tomorrow) in enumerate(pairwise(days)):
                    origins = [str(start + DAY * (i - j)) for j in range(14)]
                    quotes = [[paths[day][d, h] for h in range(24)] for d in origins]
                    score = forecast_scores(quotes, point[day], forecasts[tomorrow])
                    score.update(decision(plans[day], forecasts[day], forecasts[tomorrow]))
                    row = reported.pop((window, day))
                    self.assertEqual(
                        row,
                        {"window": window, "day": day, **{k: str(v) for k, v in score.items()}},
                        day,
                    )
                    checks.append(score)
                self.check_totals(hours, checks, diagnostics[window], count)
        self.assertFalse(reported)

    def check_totals(self, hours, checks, info, count):
        changes = [
            r["updated_delta_ticks"]
            for r in checks
            if r["scenario_target_mwh"] != r["mean_target_mwh"]
        ]
        summary = {
            "days": count,
            "hours": 24 * (count - 1),
            "levels": sum(r["level_hit"] for r in checks),
            "changed": len(changes),
            "supported": sum(x > 0 for x in changes),
            "opposed": sum(x < 0 for x in changes),
            "tied": changes.count(0),
            "mwh": 96 * count,
        }
        for key in ("hourly_hits", "shape_hits", "crps_x2744", "point_ticks"):
            summary[key] = sum(r[key] for r in checks)
        for policy in ("fixed", "mean", "scenario", "perfect"):
            power = [int(r[policy + "_mw"]) for r in hours]
            self.assertEqual(sum(power), summary["mwh"])
            summary[policy + "_ticks"] = sum(
                p * int(r["actual_ticks"]) for p, r in zip(power, hours, strict=True)
            )
        self.assertTrue(all(type(v) is int for v in info.values()))
        self.assertEqual(info, summary)

"""Verify the public NO3 daily ledgers offline, without loading the simulator."""

import csv
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

RESULTS = Path(__file__).resolve().parent / "results"
WINDOWS = {
    "water": (date(2024, 5, 1), 112),
    "winter": (date(2024, 12, 16), 98),
    "dependence": (date(2025, 5, 19), 133),
}
PAIRS = (("scenario", "fixed"), ("scenario", "mean"), ("mean", "fixed"))
INFLOW = 4 * 24  # MWh per day. All three windows avoid clock changes.


class Day(NamedTuple):
    day: str
    closing: int
    sold: int
    cash: int  # 10,000 ticks per NOK


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def daily(rows, dates, policies):
    if {r["policy"] for r in rows} != set(policies):
        raise ValueError("unexpected policies in daily ledger")
    paths = {}
    for policy in policies:
        series = [r for r in rows if r["policy"] == policy]
        if [r["day"] for r in series] != dates:
            raise ValueError(f"{policy} requires all {len(dates)} dates in order")
        path = []
        stock = 16
        for r in series:
            day, sold, cash = r["day"], int(r["mwh"]), int(r["cash_ticks"])
            if int(r["opening_mwh"]) != stock:
                raise ValueError(f"{policy} {day} has discontinuous storage")
            stock += INFLOW - sold
            if stock != int(r["closing_mwh"]) or not 0 <= stock <= 32:
                raise ValueError(f"{policy} {day} has an invalid water balance")
            if policy == "fixed" and day != dates[-1] and stock != 4:
                raise ValueError(f"fixed missed its 4 MWh target on {day}")
            if not int(r["low_ticks"]) <= cash <= int(r["high_ticks"]):
                raise ValueError(f"{policy} {day} sales fall outside the reported bounds")
            path.append(Day(day, stock, sold, cash))
        if stock != 16 or sum(d.sold for d in path) != INFLOW * len(dates):
            raise ValueError(f"{policy} did not finish with the required water budget")
        paths[policy] = path
    return paths


def periods(paths, left, right):
    """Close each interval at the first midnight with equal reservoir stocks."""
    days = energy = delta = 0
    for a, b in zip(paths[left], paths[right], strict=True):
        if not days:
            start = a.day
        days += 1
        energy += a.sold
        delta += a.cash - b.cash
        if a.closing == b.closing:
            # Equal opening and closing stocks imply equal sales volumes.
            yield {
                "left": left,
                "right": right,
                "start": start,
                "end": a.day,
                "days": str(days),
                "mwh_each": str(energy),
                "difference_ticks": str(delta),
            }
            days = energy = delta = 0


def verify():
    count = 0
    gaps = {}
    for window, (first, length) in WINDOWS.items():
        folder = RESULTS / window
        dates = [str(first + timedelta(days=i)) for i in range(length)]
        paths = daily(read(folder / "daily.csv"), dates, ("fixed", "mean", "scenario"))
        files = {"periods.csv": PAIRS}
        if window == "dependence":
            paths.update(daily(read(folder / "shuffled.csv"), dates, ("shuffled",)))
            files["matched.csv"] = (("scenario", "shuffled"),)
        sales = {p: sum(d.cash for d in path) for p, path in paths.items()}
        for filename, pairs in files.items():
            expected = []
            for left, right in pairs:
                gaps[window, left, right] = sales[left] - sales[right]
                expected.extend(periods(paths, left, right))
            if read(folder / filename) != expected:
                raise ValueError(f"{window}/{filename} differs from the daily ledger")
            count += len(expected)
    if (count, len(gaps)) != (483, 10):
        raise ValueError("expected 483 periods across 10 comparisons")

    headlines = {
        ("dependence", "scenario", "shuffled"): 51_547_400,
        ("dependence", "scenario", "fixed"): -161_684_000,
        ("winter", "scenario", "fixed"): -112_503_400,
    }
    for key, ticks in headlines.items():
        if gaps[key] != ticks:
            raise ValueError(f"headline gross sales changed for {key}")
    return gaps


if __name__ == "__main__":
    try:
        gaps = verify()
    except (OSError, KeyError, ValueError, TypeError, csv.Error) as exc:
        raise SystemExit(f"Verification failed: {exc}") from exc
    print("Verified 343 NO3 days, 483 matched periods and 10 policy comparisons.")
    for window, label, other in (
        ("dependence", "Summer 2025", "Shuffled"),
        ("dependence", "Summer 2025", "Fixed"),
        ("winter", "Winter 2024-25", "Fixed"),
        ("water", "Summer 2024", "Fixed"),
    ):
        gap = Decimal(gaps[window, "scenario", other.lower()]) / 10_000
        print(f"{label:<15} Scenario minus {other:<8} {gap:+11,.2f} NOK")
    print("Checks daily water balances and gross sales differences. Hourly prices are excluded.")

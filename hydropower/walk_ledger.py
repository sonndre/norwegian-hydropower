"""Export every decision, plus daily and aggregated diagnostics, without monetary rounding."""

import csv
from collections.abc import Iterable
from itertools import groupby
from math import fsum
from pathlib import Path

from .backtest import decision_time
from .walk_forward import METHODS, Delivery, Design


def _absolute_errors(day: Delivery, method: str) -> tuple[float, float]:
    differences = [
        p - a.price_per_mwh
        for p, a in zip(day.results[method].forecast, day.actual.intervals, strict=True)
    ]
    center = fsum(differences) / len(differences)
    return fsum(abs(x) for x in differences), fsum(abs(x - center) for x in differences)


def metrics(days: list[Delivery], method: str) -> dict:
    """Aggregate error over intervals, so a 25-hour day gets its full weight."""
    results = [d.results[method] for d in days]
    steps = [s for r in results for s in r.schedule.steps]
    full = days[0].actual.plant.capacity_m3
    errors = [_absolute_errors(d, method) for d in days] if results[0].forecast else []
    return {
        "cash": round(fsum(r.cash for r in results), 6),
        "low": round(fsum(r.low for r in results), 6),
        "high": round(fsum(r.high for r in results), 6),
        "energy_mwh": fsum(s.energy_mwh for s in steps),
        "intervals": len(steps),
        "mae": round(fsum(x for x, _ in errors) / len(steps), 8) if errors else "",
        "centered_mae": round(fsum(y for _, y in errors) / len(steps), 8) if errors else "",
        "empty": sum(abs(s.end_storage_m3) < 1e-6 for s in steps),
        "full": sum(abs(s.end_storage_m3 - full) < 1e-6 for s in steps),
        "off": sum(abs(s.power_mw) < 1e-7 for s in steps),
        "at_rating": sum(abs(s.power_mw - 10) < 1e-7 for s in steps),
    }


def _intervals(d: Delivery) -> Iterable[dict]:
    for i, actual in enumerate(d.actual.intervals):
        yield {
            "design": d.design.key,
            "start_utc": actual.start.isoformat(),
            "actual": actual.price_per_mwh,
            **{k: d.results[k].forecast[i] for k in ("daily", "weekly", "blend")},
            **{f"{k}_mw": d.results[k].schedule.steps[i].power_mw or 0 for k in METHODS},
        }


def _records(days: list[Delivery], period: str) -> Iterable[dict]:
    design = days[0].design
    for method in METHODS:
        row = {
            "design": design.key,
            "date": period,
            "currency": design.currency,
            "method": method,
            **metrics(days, method),
        }
        if len(days) == 1:
            row["weight"] = days[0].weight
            row["cutoff"] = decision_time(days[0].day).isoformat()
        yield row


def write_csv(path: Path, rows: Iterable[dict]) -> None:
    it = iter(rows)
    first = next(it)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(first), lineterminator="\n")
        writer.writeheader()
        writer.writerow(first)
        writer.writerows(it)


def write_ledgers(panel: dict[Design, list[Delivery]], folder: Path) -> None:
    write_csv(
        folder / "intervals.csv",
        (r for days in panel.values() for d in days for r in _intervals(d)),
    )
    write_csv(
        folder / "daily.csv",
        (r for days in panel.values() for d in days for r in _records([d], str(d.day))),
    )
    write_csv(
        folder / "monthly.csv",
        (
            r
            for days in panel.values()
            for month, monthdays in groupby(days, lambda d: d.day.strftime("%Y-%m"))
            for r in _records(list(monthdays), month)
        ),
    )
    write_csv(folder / "annual.csv", (r for days in panel.values() for r in _records(days, "all")))

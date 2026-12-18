"""Publish only complete, checked backtests against the frozen NO5 snapshot."""

import json
import platform
from dataclasses import asdict
from hashlib import sha256
from math import fsum
from pathlib import Path
from statistics import median

import scipy

from .backtest import Day, backtest
from .history_figure import draw_history
from .ledger import daily_rows, hourly_rows, write_csv
from .prices import DATA_DIR, load_prices
from .verify import VerificationError

LABELS = ("Flat", "Weekly", "Hindsight")


def _capture(gain: float, opportunity: float) -> float | None:
    return gain / opportunity if opportunity > 1e-6 else None


def _cash(days: tuple[Day, ...]) -> tuple[float, ...]:
    return tuple(fsum(d.outcomes[i].cash for d in days) for i in range(3))


def _sensitivity(studies):
    for capacity, days in studies.items():
        flat, weekly, bound = _cash(days)
        yield {
            "capacity_mwh": capacity,
            "opening_and_target_mwh": capacity / 2,
            "flat_nok": f"{flat:.2f}",
            "weekly_nok": f"{weekly:.2f}",
            "hindsight_nok": f"{bound:.2f}",
            "weekly_vs_flat_nok": f"{weekly - flat:.2f}",
            "captured_fraction": _capture(weekly - flat, bound - flat),
            "winning_days": sum(d.gain_nok > 1e-6 for d in days),
        }


def summary(days: tuple[Day, ...]) -> str:
    flat, weekly, bound = _cash(days)
    gain = weekly - flat
    ratio = _capture(gain, bound - flat)
    capture = f"{ratio:.2%}" if ratio is not None else "undefined"
    wins = sum(d.gain_nok > 1e-6 for d in days)
    losses = sum(d.gain_nok < -1e-6 for d in days)
    best = max(days, key=lambda d: d.gain_nok)
    worst = min(days, key=lambda d: d.gain_nok)
    missed = max(days, key=lambda d: d.opportunity_nok - d.gain_nok)
    errors = [
        abs(p.price_per_mwh - a.price_per_mwh)
        for d in days
        for p, a in zip(d.forecast.intervals, d.actual.intervals, strict=True)
    ]
    lines = [
        "# NO5 hydropower dispatch · February 2025",
        "",
        (
            f"Weekly scheduling earned **{gain:+,.2f} NOK** versus flat generation "
            f"({gain / flat:+.2%}). It captured **{capture}** of the improvement available "
            "with perfect price information."
        ),
        "",
        "| Schedule | Gross revenue (NOK) | vs flat (NOK) | Below hindsight (NOK) | MWh | NOK/MWh |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for i, cash in enumerate((flat, weekly, bound)):
        energy = fsum(d.outcomes[i].totals.energy_mwh for d in days)
        lines.append(
            f"| {LABELS[i]} | {cash:,.2f} | {cash - flat:+,.2f} | {bound - cash:,.2f} | "
            f"{energy:,.0f} | {cash / energy:,.2f} |"
        )
    lines += [
        "",
        (
            "The synthetic 10 MW plant starts and ends each day at 16 MWh in a 32 MWh reservoir. "
            "Steady inflow supplies 4 MW. All three schedules produce 96 MWh each day with no spill."
        ),
        "",
        (
            f"- Weekly won {wins} days, tied {len(days) - wins - losses} and lost {losses} against flat. "
            f"Median daily difference was {median(d.gain_nok for d in days):+,.2f} NOK."
        ),
        (
            f"- Best difference on {best.day:%d %B} was {best.gain_nok:+,.2f} NOK. "
            f"Excluding that day leaves {gain - best.gain_nok:+,.2f} NOK."
        ),
        f"- Lowest difference on {worst.day:%d %B} was {worst.gain_nok:+,.2f} NOK.",
        (
            f"- The largest gap to hindsight was {missed.opportunity_nok - missed.gain_nok:,.2f} NOK "
            f"on {missed.day:%d %B}."
        ),
        (
            f"- Mean absolute error across the {len(errors)} hourly forecasts was "
            f"{fsum(errors) / len(errors):,.2f} NOK/MWh."
        ),
        "",
        (
            "The weekly rule copies the same Oslo hour from seven days earlier and fixes dispatch "
            "at 11:45 on the preceding day. Hindsight is an upper bound. These gross revenues "
            "assume full delivery, constant conversion and zero costs."
        ),
        "",
        (
            "This one-month comparison measures the value of timing against a flat schedule. "
            "Equal forecast prices can lead to different realized revenues. We retain the "
            "locked solver's choice without selecting ties on realized prices."
        ),
        "",
        (
            "Historical prices from [Hva koster strømmen?](https://www.hvakosterstrommen.no/strompris-api) "
            "use the provider's indicative NOK conversion, excluding VAT."
        ),
    ]
    return "\n".join(lines)


def run_history(destination: Path) -> str:
    prices = load_prices()
    studies = {c: backtest(prices, c) for c in (16, 32, 64)}
    days = studies[32]
    for small, medium, large in zip(*studies.values(), strict=True):
        if (
            small.opportunity_nok > medium.opportunity_nok + 1e-6
            or medium.opportunity_nok > large.opportunity_nok + 1e-6
        ):
            raise VerificationError(f"{small.day} extra storage reduced the hindsight bound")
    report = summary(days)
    metadata = {
        "area": "NO5",
        "timezone": "Europe/Oslo",
        "currency": "NOK/MWh",
        "first_delivery": str(days[0].day),
        "last_delivery": str(days[-1].day),
        "history_hours": 168,
        "scored_hours": sum(len(d.actual.intervals) for d in days),
        "price_source": "https://www.hvakosterstrommen.no/strompris-api",
        "snapshot_manifest_sha256": sha256((DATA_DIR / "manifest.json").read_bytes()).hexdigest(),
        "parser": "NO5-hourly-v1, NOK_per_kWh multiplied by 1000",
        "forecast": "D-7 local hour, assumed known after delivery. Commit 11:45 Oslo D-1.",
        "plant": asdict(days[0].actual.plant),
        "steady_inflow_m3s": days[0].actual.intervals[0].inflow_m3s,
        "storage_cases_mwh": list(studies),
        "python": platform.python_version(),
        "solver": f"SciPy {scipy.__version__} linprog highs, native ties, chronological columns",
        "dual_feasibility_tolerance": 1e-9,
        "objective": "gross NOK, no costs or terminal credit, full acceptance",
    }
    destination.mkdir(parents=True, exist_ok=True)
    write_csv(destination / "daily.csv", daily_rows(days))
    write_csv(destination / "hourly.csv", hourly_rows(days))
    write_csv(destination / "storage.csv", _sensitivity(studies))
    (destination / "run.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    draw_history(days, destination)
    links = (
        "\n\n![Cumulative and daily revenue differences](month.png)\n\n"
        "![Day with the smallest gain over flat](worst-day.png)\n\n"
        "[Daily results](daily.csv) · [Hourly decisions](hourly.csv) · "
        "[Storage sensitivity](storage.csv) · [Run settings](run.json)\n"
    )
    (destination / "summary.md").write_text(report + links, encoding="utf-8", newline="\n")
    return report

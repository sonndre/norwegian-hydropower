"""Audit the frozen policies after settlement, then publish the six-month study."""

import json
import platform
from hashlib import sha256
from itertools import groupby
from math import fsum
from pathlib import Path
from statistics import median

import scipy

from .backtest import Day
from .bounds import optimum
from .history_figure import draw_worst
from .holdout import PROTOCOL_SHA256, holdout
from .holdout_figure import draw_holdout
from .ledger import daily_rows, hourly_rows, write_csv
from .prices import HOLDOUT_DIR, load_holdout
from .verify import VerificationError

MANIFEST_SHA256 = "3ae8912593a62c27743fd7047353c8685d39c256102513052d2ba51c0e93441d"


def _ore(value: float) -> int:
    amount = round(value * 100)
    if abs(amount / 100 - value) > 1e-6:
        raise VerificationError("expected amounts in whole øre for this frozen fixture")
    return amount


def audit(day: Day) -> tuple[int, int]:
    """Check both optimization objectives and bound tie sensitivity after dispatch."""
    actual = [_ore(p.price_per_mwh) for p in day.actual.intervals]
    forecast = [_ore(p.price_per_mwh) for p in day.forecast.intervals]
    best, low, high = optimum(forecast, actual)
    predicted = fsum(
        p * s.energy_mwh for p, s in zip(forecast, day.weekly.schedule.steps, strict=True)
    )
    if abs(predicted - best) > 1e-4 or not low <= _ore(day.weekly.cash) <= high:
        raise VerificationError(f"{day.day} weekly plan disagrees with independent optimization")
    if _ore(day.outcomes[-1].cash) != optimum(actual, actual)[0]:
        raise VerificationError(f"{day.day} hindsight failed independent optimization")
    return low, high


def _total(days):
    return tuple(
        fsum(o.cash for o in policy) for policy in zip(*(d.outcomes for d in days), strict=True)
    )


def _margin(d: Day) -> float:
    return d.weekly.cash - d.outcomes[1].cash


def monthly_rows(days, bounds):
    for month, group in groupby(days, key=lambda d: d.day.strftime("%Y-%m")):
        sample = tuple(group)
        flat, january, weekly, hindsight = _total(sample)
        low, high = (sum(col) / 100 for col in zip(*(bounds[d.day] for d in sample), strict=True))
        yield {
            "month_oslo": month,
            "days": len(sample),
            "mwh_each": fsum(d.weekly.totals.energy_mwh for d in sample),
            "flat_nok": f"{flat:.2f}",
            "january_nok": f"{january:.2f}",
            "weekly_nok": f"{weekly:.2f}",
            "hindsight_nok": f"{hindsight:.2f}",
            "weekly_vs_flat_nok": f"{weekly - flat:.2f}",
            "january_vs_flat_nok": f"{january - flat:.2f}",
            "weekly_vs_january_nok": f"{weekly - january:.2f}",
            "min_weekly_vs_january_nok": f"{low - january:.2f}",
            "max_weekly_vs_january_nok": f"{high - january:.2f}",
            "weekly_wins_vs_january": sum(_margin(d) > 1e-6 for d in sample),
            "weekly_losses_vs_january": sum(_margin(d) < -1e-6 for d in sample),
        }


def _daily(days, bounds):
    for day, row in zip(days, daily_rows(days), strict=True):
        low, high = bounds[day.day]
        row["weekly_min_nok"] = f"{low / 100:.2f}"
        row["weekly_max_nok"] = f"{high / 100:.2f}"
        yield row


def summary(days, bounds, months):
    flat, january, weekly, hindsight = _total(days)
    margins = [_margin(d) for d in days]
    wins = sum(v > 1e-6 for v in margins)
    losses = sum(v < -1e-6 for v in margins)
    best, worst = max(days, key=_margin), min(days, key=_margin)
    low, high = (sum(col) / 100 for col in zip(*bounds.values(), strict=True))
    errors = [
        abs(f.price_per_mwh - a.price_per_mwh)
        for d in days
        for f, a in zip(d.forecast.intervals, d.actual.intervals, strict=True)
    ]
    lines = [
        "# NO5 · April–September 2025",
        "",
        f"**The weekly schedule earned {weekly - january:,.2f} NOK more than the fixed January plan.** Weekly won {wins} days, lost {losses} and tied {len(days) - wins - losses}.",
        "",
        "| Policy | Gross NOK | vs flat (NOK) | Below hindsight (NOK) | MWh | NOK/MWh | Opportunity captured |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for i, value in enumerate((flat, january, weekly, hindsight)):
        energy = fsum(d.outcomes[i].totals.energy_mwh for d in days)
        share = (
            f"{(value - flat) / (hindsight - flat):.2%}" if hindsight - flat > 1e-6 else "undefined"
        )
        lines.append(
            f"| {days[0].outcomes[i].name} | {value:,.2f} | {value - flat:+,.2f} | "
            f"{hindsight - value:,.2f} | {energy:,.0f} | {value / energy:,.2f} | {share} |"
        )
    lines += [
        "",
        "Each delivery day starts and ends at 16 MWh. All four policies use the same synthetic 10 MW plant, 32 MWh reservoir and 4 MW steady inflow. Hindsight is a daily upper bound.",
        "",
        "![Cumulative gross revenue relative to flat and monthly weekly minus January](comparison.png)",
        "",
        "## Weekly schedule compared with the fixed January plan",
        "",
        "| Month | Net difference (NOK) | Weekly wins | Low under ties (NOK) | High under ties (NOK) |",
        "|---|---:|---:|---:|---:|",
    ]
    for m in months:
        lines.append(
            f"| {m['month_oslo']} | {float(m['weekly_vs_january_nok']):+,.2f} | "
            f"{m['weekly_wins_vs_january']}/{m['days']} | "
            f"{float(m['min_weekly_vs_january_nok']):+,.2f} | "
            f"{float(m['max_weekly_vs_january_nok']):+,.2f} |"
        )
    lines += [
        "",
        f"The median daily difference was {median(margins):+,.2f} NOK. The largest gain was {_margin(best):+,.2f} NOK on {best.day:%d %B}. The largest loss was {_margin(worst):+,.2f} NOK on {worst.day:%d %B}.",
        "",
        "![Day with the lowest weekly revenue relative to the January schedule](worst-day.png)",
        "",
        f"Equally optimal weekly plans could settle differently on {sum(lo != hi for lo, hi in bounds.values())} days. Across all ties, weekly minus January ranged from {low - january:+,.2f} to {high - january:+,.2f} NOK. These bounds were calculated after commitment.",
        "",
        f"Weekly price MAE was {fsum(errors) / len(errors):,.2f} NOK/MWh over {len(errors):,} hours. The forecast used the same local hour seven days earlier, except 6 April at 02:00, which used 23 March because of the spring clock change.",
        "",
        "Historical prices from [Hva koster strømmen?](https://www.hvakosterstrommen.no/strompris-api) use the provider’s NOK conversion excluding VAT. Gross revenue assumes full delivery and zero costs.",
        "",
        "[Monthly detail](monthly.csv) · [Daily detail](daily.csv) · [Hourly decisions](hourly.csv) · [Run record](run.json)",
    ]
    return "\n".join(lines)


def run_holdout(destination: Path) -> str:
    if sha256((HOLDOUT_DIR / "manifest.json").read_bytes()).hexdigest() != MANIFEST_SHA256:
        raise VerificationError("NO5 holdout source manifest has changed")
    prices = load_holdout()
    days = holdout(prices)
    bounds = {d.day: audit(d) for d in days}
    months = list(monthly_rows(days, bounds))
    report = summary(days, bounds, months)
    metadata = {
        "area": "NO5",
        "timezone": "Europe/Oslo",
        "first_delivery": str(days[0].day),
        "last_delivery": str(days[-1].day),
        "strategy_spec_sha256": PROTOCOL_SHA256,
        "snapshot_manifest_sha256": MANIFEST_SHA256,
        "source_hours": sum(map(len, prices.values())),
        "scored_hours": sum(len(d.actual.intervals) for d in days),
        "currency": "NOK/MWh",
        "price_source": "https://www.hvakosterstrommen.no/strompris-api",
        "python": platform.python_version(),
        "scipy": scipy.__version__,
        "solver": "linprog HiGHS, chronological columns, native ties, dual tolerance 1e-9",
        "verification": "Physical replay and independent integer dynamic program after settlement",
    }
    destination.mkdir(parents=True, exist_ok=True)
    write_csv(destination / "hourly.csv", hourly_rows(days))
    write_csv(destination / "daily.csv", _daily(days, bounds))
    write_csv(destination / "monthly.csv", months)
    draw_holdout(days, destination)
    draw_worst(min(days, key=_margin), destination / "worst-day.png")
    (destination / "run.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (destination / "summary.md").write_text(report + "\n", encoding="utf-8", newline="\n")
    return report

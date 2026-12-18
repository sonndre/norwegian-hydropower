"""Separate the quality of hourly forecasts, reservoir decisions and realized sales."""

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

from ..hydrology.figure import BLUE, INK, RULE, RUST, SLATE, TEAL


def _read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _differences(ax, dates, values, *, money):
    """Place each comparison on its closing date, including zero differences."""
    colors = [BLUE if v > 0 else RUST if v < 0 else SLATE for v in values]
    ax.vlines(dates, 0, values, color=colors, lw=1.3)
    ax.scatter(dates, values, c=colors, s=[11 if v else 4 for v in values], zorder=3)
    ax.axhline(0, lw=0.85, color=SLATE, zorder=0)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=RULE, lw=0.8)
    ax.spines[:].set_visible(False)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.tick_params(length=0, pad=6, colors=SLATE, labelsize=9.5, labelbottom=money)
    ax.margins(y=0.12)
    if not any(values):
        ax.set_ylim(-1, 1)


def draw(output: Path) -> None:
    scores, periods = (_read(output / name) for name in ("scores.csv", "matched.csv"))
    if len(scores) != 132 or sum(int(p["days"]) for p in periods) != 133:
        raise ValueError("expected a full NO3 window and 132 updates")
    if any((p["left"], p["right"]) != ("scenario", "shuffled") for p in periods):
        raise ValueError("expected Scenario minus Shuffled")
    crps = sum(int(r["crps_x2744"]) for r in scores) / Decimal(len(scores) * 24 * 2744 * 10_000)
    scale = Decimal(len(scores) * 276 * (196 * 10_000) ** 2)
    variograms = [
        sum(int(r[key]) for r in scores) / scale for key in ("scenario_vs", "shuffled_vs")
    ]
    targets = [int(r["scenario_target_mwh"]) - int(r["shuffled_target_mwh"]) for r in scores]
    cash = [int(p["difference_ticks"]) for p in periods]
    total = sum(cash) / Decimal(10_000)

    fig = Figure(figsize=(12, 6.8), dpi=160, facecolor="white")

    def label(x, y, text, color=INK, size=10.5, bold=False, align="left"):
        weight = "bold" if bold else "normal"
        fig.text(x, y, text, ha=align, va="center", color=color, size=size, weight=weight)

    label(0.05, 0.94, "NO3    /    SCENARIO − SHUFFLED", BLUE, 11, True)
    label(
        0.955,
        0.94,
        "19 May – 28 Sep 2025    ·    133 days    ·    Synthetic 10 MW plant",
        SLATE,
        align="right",
    )
    label(0.05, 0.858, "What changes when we shuffle hourly prices across paths?", INK, 19, True)
    label(
        0.05,
        0.789,
        "Both policies see the same 14 prices per hour. Scenario keeps each 24-hour path intact. Shuffled mixes prices across paths.",
        SLATE,
        11,
    )

    label(0.05, 0.675, "Forecast scores", INK, 13, True)
    label(0.05, 0.62, "Against the next Blend forecast", SLATE)
    label(0.05, 0.535, "Hourly CRPS   ·   NOK/MWh", INK, 11, True)
    label(0.05, 0.465, f"{crps:,.2f}", TEAL, 18, True)
    label(0.305, 0.465, "Both policies", SLATE, align="right")
    label(0.05, 0.365, "Variogram   ·   (NOK/MWh)²", INK, 11, True)
    for name, score, y in zip(("Scenario", "Shuffled"), variograms, (0.30, 0.211), strict=True):
        label(0.05, y, name)
        label(0.305, y, f"{score:,.2f}", TEAL, 11, True, "right")
        width = 0.255 * float(score / max(variograms)) if max(variograms) else 0
        fig.add_artist(
            Line2D([0.05, 0.05 + width], [y - 0.035] * 2, color=TEAL, lw=6, solid_capstyle="butt")
        )

    x = 0.401
    label(x, 0.675, "Closing target   ·   MWh", INK, 12, True)
    count = sum(v != 0 for v in targets)
    label(0.955, 0.675, f"{count} of 132 targets differ", SLATE, align="right")
    upper = fig.add_axes((x, 0.47, 0.554, 0.16))
    lower = fig.add_axes((x, 0.208, 0.554, 0.14), sharex=upper)
    _differences(upper, [date.fromisoformat(r["day"]) for r in scores], targets, money=False)
    _differences(
        lower,
        [date.fromisoformat(p["end"]) for p in periods],
        [v / 10_000 for v in cash],
        money=True,
    )
    label(x, 0.395, "Gross sales   ·   NOK", INK, 12, True)
    gains, losses = sum(v > 0 for v in cash), sum(v < 0 for v in cash)
    label(
        0.577, 0.395, f"{gains} gains   ·   {losses} losses   ·   {cash.count(0)} ties", SLATE, 10
    )
    amount = f"{total:+,.2f}" if total else "0.00"
    label(0.955, 0.395, amount.replace("-", "−") + " NOK overall", INK, 11, True, "right")
    lower.set_xticks(
        [date(2025, m, d) for m, d in ((5, 19), (6, 1), (7, 1), (8, 1), (9, 1), (9, 28))],
        ["19 May", "1 Jun", "1 Jul", "1 Aug", "1 Sep", "28 Sep"],
    )
    lower.margins(x=0.02)

    fig.add_artist(Line2D([0.05, 0.955], [0.126] * 2, color=RULE, lw=0.9))
    label(
        0.05,
        0.087,
        "Lower scores are better. The variogram compares price differences across all 276 pairs of hours per day.",
        SLATE,
        10,
    )
    label(
        0.05,
        0.042,
        "Targets use Scenario’s opening stock. Sales are shown when both policies have the same stock again. Gray dots mark ties.",
        SLATE,
        10,
    )
    FigureCanvasAgg(fig).print_png(
        output / "comparison.png", metadata={"Software": "NO3 hourly dependence"}
    )

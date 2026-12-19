"""Cumulative gross sales at equal reservoir stocks in the NO3 experiment."""

import csv
from datetime import date
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import StrMethodFormatter

from hydropower.forecast import DAY, TICKS
from hydropower.formatting import nok

from .opening import DAYS

INK, MUTED, RULE = "#202321", "#505957", "#d9ddd9"
BLUE, RUST = "#145887", "#9b3f22"


def _cumulative(path: Path) -> tuple[list[date], list[int]]:
    """Accumulate integer cash ticks only on dates when inventories match."""
    dates = [DAYS[0] - DAY]  # Zero at the opening of 19 May, before any sales.
    ticks = [0]
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if (row["left"], row["right"]) != ("scenario", "shuffled"):
                raise ValueError("expected Scenario minus Shuffled")
            start, end = date.fromisoformat(row["start"]), date.fromisoformat(row["end"])
            if (
                start != dates[-1] + DAY
                or end < start
                or int(row["days"]) != (end - start).days + 1
            ):
                raise ValueError("expected contiguous matched periods")
            dates.append(end)
            ticks.append(ticks[-1] + int(row["difference_ticks"]))
    if dates[-1] != DAYS[-1]:
        raise ValueError("expected the full NO3 window")
    return dates, ticks


def draw(output: Path) -> None:
    dates, ticks = _cumulative(output / "matched.csv")
    values = [v / TICKS for v in ticks]
    fig = Figure(figsize=(7.2, 4.3), dpi=240, facecolor="#fefdfa")
    fig.text(0.035, 0.88, "Scenario − Shuffled", family="DejaVu Serif", size=23, color=INK)
    fig.text(0.035, 0.79, "Central Norway (NO3) · 19 May – 28 Sep 2025", size=16, color=MUTED)
    fig.text(0.035, 0.67, "Cumulative gap in simulated gross sales (NOK)", size=16, color=INK)

    ax = fig.add_axes((0.155, 0.15, 0.766, 0.467), facecolor="none")
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    ax.set_xlim(dates[0], dates[-1])
    ax.set_ylim(-1500, 5900)
    ax.set_yticks([0, 2000, 4000])
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="y", color=RULE, lw=0.9)
    ax.axhline(0, color=MUTED, lw=1)
    ax.set_xticks(
        [DAYS[0], date(2025, 7, 1), date(2025, 8, 15), DAYS[-1]],
        ["19 May", "1 Jul", "15 Aug", "28 Sep"],
    )
    ax.tick_params(length=0, pad=6, colors=MUTED, labelsize=16)

    ax.step(dates, values, where="post", color=BLUE, lw=2.5, clip_on=False)
    low = ticks.index(min(ticks))
    for i, color, offset, align in [(low, RUST, 13, "left"), (-1, BLUE, -12, "right")]:
        point = dates[i], values[i]
        ax.plot(*point, "o", color=color, markersize=6, clip_on=False)
        amount = ("+" if ticks[i] > 0 else "") + nok(ticks[i])
        ax.annotate(
            amount,
            point,
            (offset, 0),
            textcoords="offset points",
            ha=align,
            va="center",
            size=17,
            color=color,
            weight="bold" if i == -1 else "normal",
        )

    FigureCanvasAgg(fig).print_png(
        output / "comparison.png", metadata={"Software": "NO3 hourly dependence"}
    )

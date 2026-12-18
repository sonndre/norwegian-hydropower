"""Offline comparison of the four policies in the NO5 holdout."""

from itertools import accumulate
from math import fsum
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

from .backtest import Day
from .history_figure import BLUE, INK, RULE, RUST, SLATE, TEAL


def draw_holdout(days: tuple[Day, ...], destination: Path) -> None:
    """Plot end-of-day gains over flat and compare the two competing schedules."""
    gains = []
    starts = []
    for i, day in enumerate(days):
        flat, january, weekly, hindsight = day.outcomes
        gains.append(tuple(run.cash - flat.cash for run in (january, weekly, hindsight)))
        if i == 0 or day.day.month != days[i - 1].day.month:
            starts.append(i)
    ends = starts[1:] + [len(days)]
    centers = [(a + b) / 2 for a, b in zip(starts, ends, strict=True)]
    # A positive difference means the weekly schedule earned more in that month.
    monthly = [fsum(w - j for j, w, _ in gains[a:b]) for a, b in zip(starts, ends, strict=True)]
    margin = fsum(monthly)
    days_won = sum(w > j + 1e-6 for j, w, _ in gains)
    winner, other = ("Weekly", "the January plan") if margin > 0 else ("The January plan", "Weekly")
    title = f"{winner} earned {abs(margin):,.2f} NOK more than {other}"
    if abs(margin) <= 1e-6:
        title = "Weekly and the January plan earned the same revenue"

    fig = Figure(figsize=(11.5, 8), dpi=160, facecolor="white")
    period = f"{days[0].day:%d %b} – {days[-1].day:%d %b %Y}"
    fig.text(0.055, 0.946, f"NO5    /    {period}", size=11, color=BLUE, weight="bold")
    fig.text(0.958, 0.946, "Historical prices   ·   Synthetic plant", ha="right", color=SLATE)
    fig.text(0.055, 0.881, title, size=19, weight="bold", color=INK)
    fig.text(
        0.055,
        0.837,
        f"The weekly plan won {days_won} days. Different choices at tied forecast prices can reverse the August result.",
        size=11.5,
        color=SLATE,
    )

    total, bars = fig.subplots(2, 1, sharex=True, height_ratios=(1.4, 1))
    fig.subplots_adjust(left=0.115, right=0.756, top=0.737, bottom=0.095, hspace=0.58)
    total.set_xlim(0, len(days))
    for axis, label in (
        (total, "Cumulative gross revenue relative to flat generation (NOK)"),
        (bars, "Monthly gross revenue difference, Weekly minus January (NOK)"),
    ):
        axis.set_title(label, loc="left", fontsize=12, color=INK, weight="bold", pad=12)
        axis.spines[:].set_visible(False)
        axis.tick_params(length=0, pad=8, colors=SLATE, labelsize=10)
        axis.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
        axis.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        axis.set_axisbelow(True)
        axis.grid(axis="y", color=RULE, lw=0.8)
        axis.axhline(0, color=SLATE, lw=1.2)
        for boundary in starts[1:]:
            axis.axvline(boundary, color="#E9EFF4", lw=0.8, zorder=0)
    bars.set_xticks(centers, [days[i].day.strftime("%b") for i in starts])
    total.tick_params(labelbottom=True)

    # The right-hand key stays legible even when two policies end close together.
    styles = (("Fixed January", RUST, "-."), ("Weekly", BLUE, "-"), ("Hindsight bound", TEAL, "--"))
    labels = [(0.0, "Flat reference", SLATE, "-")]
    for values, (name, color, style) in zip(zip(*gains, strict=True), styles, strict=True):
        cash = list(accumulate(values, initial=0.0))
        total.plot(cash, color=color, ls=style, lw=2.4)
        total.plot(len(days), cash[-1], "o", color=color, ms=5, clip_on=False)
        labels.append((fsum(values), name, color, style))
    total.margins(y=0.08)
    for i, (value, name, color, style) in enumerate(sorted(labels, reverse=True)):
        y = 0.948 - i * 0.251
        total.plot(
            [1.044, 1.107],
            [y, y],
            transform=total.transAxes,
            color=color,
            lw=2.5,
            ls=style,
            clip_on=False,
        )
        total.text(1.126, y, name, color=color, transform=total.transAxes, va="center", size=10)
        amount = f"{value:+,.0f} NOK" if abs(value) > 1e-6 else "0 NOK"
        total.text(
            1.044, y - 0.133, amount, transform=total.transAxes, color=INK, size=11.5, weight="bold"
        )

    for x, value, a, b in zip(centers, monthly, starts, ends, strict=True):
        color = BLUE if value >= 0 else RUST
        bars.bar(x, value, width=(b - a) * 0.59, color=color)
        bars.annotate(
            f"{value:+,.2f}",
            (x, value),
            xytext=(0, 5 if value >= 0 else -5),
            textcoords="offset points",
            ha="center",
            va="bottom" if value >= 0 else "top",
            color=color,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.6},
            size=10,
            weight="bold",
        )
    low, high = min(0, *monthly), max(0, *monthly)
    pad = (high - low or 1) * 0.21
    bars.set_ylim(low - pad if low < 0 else 0, high + pad)
    bars.text(
        1.044, 0.88, "Months won", transform=bars.transAxes, size=12, weight="bold", color=INK
    )
    wins = sum(v > 1e-6 for v in monthly)
    losses = sum(v < -1e-6 for v in monthly)
    for i, (label, count, color) in enumerate(
        (
            ("Weekly", wins, BLUE),
            ("Fixed January", losses, RUST),
            ("Ties", len(monthly) - wins - losses, SLATE),
        )
    ):
        y = 0.63 - 0.235 * i
        bars.text(1.044, y, label, transform=bars.transAxes, color=color, size=11)
        bars.text(
            1.285,
            y,
            str(count),
            transform=bars.transAxes,
            color=color,
            weight="bold",
            ha="right",
            size=12,
        )

    FigureCanvasAgg(fig).print_png(
        destination / "comparison.png", metadata={"Software": "Hydropower simulator"}
    )

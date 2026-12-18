"""Realized cash differences and a forecast-only example of the value of storage."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from itertools import accumulate, pairwise
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

from ..hydrology.figure import BLUE, INK, RULE, RUST, SLATE, TEAL


def _example(curves, days):
    """Pick the earliest largest target gap without passing in realized cash."""
    grouped = defaultdict(list)
    for r in curves:
        grouped[r["day"]].append(r)
    if grouped.keys() != set(days[:-1]):
        raise ValueError("expected all non-terminal forecasts")
    candidates = []
    levels = range(33)
    for day in days[:-1]:
        rows = sorted(grouped[day], key=lambda r: r["stock_mwh"])
        if [r["stock_mwh"] for r in rows] != list(levels):
            raise ValueError("incomplete or duplicated water curve")
        today = [r["today_ticks"] for r in rows]
        future = [r["expected_x196"] for r in rows]
        # The first maximizer on an ascending grid uses the least stored water.
        mean = max(levels, key=lambda i: today[i] + rows[i]["mean_ticks"])
        target = max(levels, key=lambda i: 196 * today[i] + future[i])
        candidates.append((day, target, mean, today, future))
    return max(candidates, key=lambda c: abs(c[1] - c[2]))


def _money(units, divisor):
    amount = Decimal(units) / divisor
    precision = 7 if abs(amount) < Decimal("0.005") else 2
    return f"{amount:+,.{precision}f}".replace("-", "−") if units else "0.00"


def draw(output: Path, daily: list[dict], curves: list[dict]) -> None:
    days = [str(date(2024, 5, 1) + timedelta(days=i)) for i in range(112)]
    day, target, mean, today, future = _example(curves, days)
    records = {(r["day"], r["policy"]): r for r in daily}
    if len(daily) != 336 or records.keys() != {
        (d, p) for d in days for p in ("fixed", "mean", "scenario")
    }:
        raise ValueError("need 112 matched dates per policy")
    if records[day, "scenario"]["closing_mwh"] != target:
        raise ValueError("forecast example disagrees with the chosen closing stock")
    costs = [196 * (a - b) for a, b in pairwise(today)]
    values = [b - a for a, b in pairwise(future)]
    scale = 196 * 10_000

    fig = Figure(figsize=(12, 7.2), dpi=160, facecolor="white")

    def label(x, y, text, color=INK, size=10, bold=False, align="left"):
        weight = "bold" if bold else "normal"
        fig.text(x, y, text, ha=align, va="center", color=color, size=size, weight=weight)

    label(0.05, 0.945, "NO3    /    1 MAY – 20 AUG 2024", BLUE, 11, True)
    label(0.955, 0.945, "Historical replay   ·   Synthetic 10 MW plant", SLATE, align="right")
    label(0.05, 0.867, "How much is one more MWh of stored water worth?", INK, 20, True)
    label(
        0.05,
        0.805,
        "Scenario values tomorrow’s water across price forecasts. Mean uses average prices. Fixed sets a storage target.",
        SLATE,
        11.5,
    )
    label(0.05, 0.713, "Cumulative gross sales difference   ·   NOK", INK, 12, True)
    when = date.fromisoformat(day)
    label(0.521, 0.713, f"Forecast for {when.day} {when:%B}   ·   NOK/MWh", INK, 12, True)
    left = fig.add_axes((0.11, 0.383, 0.355, 0.244))
    right = fig.add_axes((0.58, 0.383, 0.375, 0.244))
    for ax in (left, right):
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=6, labelsize=9.5, colors=SLATE)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color=RULE, lw=0.8)
    for i, (key, color, style) in enumerate((("fixed", BLUE, "-"), ("mean", RUST, "--"))):
        gaps = [records[d, "scenario"]["cash_ticks"] - records[d, key]["cash_ticks"] for d in days]
        running = [v / 10_000 for v in accumulate(gaps, initial=0)]
        left.plot(running, color=color, ls=style, lw=2, label=f"Scenario − {key.title()}")
        left.scatter(112, running[-1], color=color, clip_on=False, zorder=3, s=25)
        label(0.05, 0.215 - i * 0.052, f"Scenario minus {key.title()}", color, 10.5, True)
        label(0.465, 0.215 - i * 0.052, _money(sum(gaps), 10_000), color, 10.5, True, "right")
    left.set_xlim(0, 112)
    left.set_xticks([0, 31, 61, 92, 112], ["Start", "31 May", "30 Jun", "31 Jul", "20 Aug"])
    label(0.05, 0.279, "Difference over 112 days", SLATE)
    label(0.465, 0.279, "NOK", SLATE, align="right")

    # Discrete increments apply to whole intervals. Draw each segment without smoothing.
    right.axvline(target, color=SLATE, ls=":", lw=1.5)
    for seq, color, style, name in (
        (costs, RUST, "--", "Cost today"),
        (values, TEAL, "-", "Expected value tomorrow"),
    ):
        right.stairs(
            [v / scale for v in seq],
            range(33),
            baseline=None,
            color=color,
            ls=style,
            zorder=3 if style == "--" else 2,
            lw=2,
            label=name,
        )
    right.set_xlim(-0.4, 32.4)
    right.set_xticks(range(0, 33, 4))
    right.set_xlabel("Closing stock   ·   MWh", color=SLATE, fontsize=9.5)
    for ax in (left, right):
        low, high = ax.dataLim.intervaly
        if low <= 0 <= high:
            ax.axhline(0, color=SLATE, lw=1, zorder=1)
        if low == high:
            ax.set_yticks([low])
        else:
            ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
        if high - low >= 5:
            ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.legend(
            loc="lower left",
            bbox_to_anchor=(-0.17, 1.035),
            frameon=False,
            ncols=2,
            columnspacing=1.15,
            handlelength=1.8,
            handletextpad=0.5,
            fontsize=9.6,
            labelcolor=INK,
        )

    label(
        0.521,
        0.267,
        f"Closing target     /     Scenario  {target} MWh     ·     Mean  {mean} MWh",
        INK,
        10.5,
        True,
    )
    for i, (title, j) in enumerate((("Left slope", target - 1), ("Right slope", target))):
        y = 0.215 - i * 0.052
        valid = 0 <= j < 32
        interval = f"   ·   {j} to {j + 1} MWh" if valid else ""
        amount = (
            _money(values[j] - costs[j], scale) + " NOK/MWh" if valid else "Outside storage limits"
        )
        label(0.521, y, title + interval, SLATE)
        label(0.955, y, amount, INK, 10, True, "right")
    fig.add_artist(Line2D([0.05, 0.955], [0.12, 0.12], color=RULE, lw=0.9))
    label(
        0.05,
        0.082,
        "The example uses the largest target gap from the same opening stock. The dotted line marks the Scenario choice.",
        SLATE,
        9.8,
    )
    label(
        0.05,
        0.042,
        "Each slope is tomorrow’s expected value minus today’s cost of saving one MWh. Gross sales exclude operating costs.",
        SLATE,
        9.8,
    )
    FigureCanvasAgg(fig).print_png(
        output / "comparison.png", metadata={"Software": "NO3 water value"}
    )

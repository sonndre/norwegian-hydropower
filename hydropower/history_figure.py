"""Two offline figures for the hourly NO5 study, using only verified outcomes."""

from itertools import accumulate
from math import fsum
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

from .backtest import Day

INK, SLATE, RULE = "#142F46", "#51667A", "#D9E2E9"
BLUE, TEAL, RUST = "#2459AC", "#007467", "#B54418"


def _header(fig: Figure, period: str, title: str, summary: str) -> None:
    fig.text(0.09, 0.95, f"NO5    /    {period}", color=BLUE, size=11, weight="bold")
    fig.text(0.965, 0.95, "Historical prices   ·   Synthetic plant", ha="right", color=SLATE)
    fig.text(0.09, 0.887, title, size=19, weight="bold", color=INK)
    fig.text(0.09, 0.842, summary, size=11.5, color=SLATE)


def _panel(axis, title: str) -> None:
    axis.set_title(title, loc="left", color=INK, size=12, weight="bold", pad=12)
    axis.spines[:].set_visible(False)
    axis.tick_params(length=0, pad=7, colors=SLATE, labelsize=10)
    axis.yaxis.set_major_formatter(StrMethodFormatter("{x:,.6g}"))
    axis.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
    axis.set_axisbelow(True)
    axis.grid(axis="y", color=RULE, lw=0.8)


def _save(fig: Figure, path: Path) -> None:
    FigureCanvasAgg(fig).print_png(path, metadata={"Software": "Hydropower simulator"})


def _month(days: tuple[Day, ...], path: Path) -> None:
    daily = [day.gain_nok for day in days]
    potential = [d.opportunity_nok for d in days]
    gain, opportunity = fsum(daily), fsum(potential)
    wins = sum(value > 1e-6 for value in daily)
    summary = f"The weekly rule beat flat output on {wins} of {len(days)} days."
    if opportunity > 1e-6:
        summary += f" It captured {gain / opportunity:.1%} of the gain available in hindsight."
    period = f"{days[0].day:%d}–{days[-1].day:%d %B %Y}"
    fig = Figure(figsize=(11, 7.2), dpi=160, facecolor="white")
    _header(
        fig,
        period,
        f"Weekly dispatch vs flat generation     {gain:+,.0f} NOK",
        summary,
    )
    total, bars = fig.subplots(2, 1, sharex=True, height_ratios=(1.3, 1))
    fig.subplots_adjust(left=0.09, right=0.77, top=0.743, bottom=0.13, hspace=0.55)
    _panel(total, "Cumulative gross revenue difference from flat (NOK)")
    _panel(bars, "Daily gross revenue difference from flat (NOK)")
    n = len(days)
    total.set_xlim(0, n + 0.6)
    for axis in (total, bars):
        axis.axhline(0, color=SLATE, lw=1)
        axis.margins(y=0.14)

    for values, label, color, style, y in (
        (potential, "Hindsight bound", TEAL, "--", 0.82),
        (daily, "Weekly (D−7)", BLUE, "-", 0.34),
    ):
        series = list(accumulate(values, initial=0.0))
        total.plot(range(n + 1), series, color=color, ls=style, lw=2.5)
        total.plot(n, series[-1], "o", color=color, ms=6)
        total.plot(
            [1.025, 1.085],
            [y, y],
            transform=total.transAxes,
            clip_on=False,
            color=color,
            ls=style,
            lw=2.5,
        )
        total.text(1.1, y, label, transform=total.transAxes, color=color, va="center")
        total.text(
            1.025,
            y - 0.18,
            f"{series[-1]:+,.0f} NOK",
            transform=total.transAxes,
            color=INK,
            weight="bold",
            size=12,
        )

    bars.bar(range(1, n + 1), daily, width=0.72, color=[BLUE if v >= 0 else RUST for v in daily])
    best = "Largest gain" if max(daily) > 0 else "Best day"
    worst = "Smallest gain" if min(daily) >= 0 else "Largest loss"
    for pick, label, y in ((max, best, 0.84), (min, worst, 0.35)):
        day = pick(days, key=lambda d: d.gain_nok)
        bars.text(1.025, y, f"{label}  ·  {day.day:%d %b}", transform=bars.transAxes, color=SLATE)
        bars.text(
            1.025,
            y - 0.21,
            f"{day.gain_nok:+,.2f} NOK",
            transform=bars.transAxes,
            color=BLUE if day.gain_nok >= 0 else RUST,
            weight="bold",
            size=12,
        )
    ticks = range(2, n + 1, 2)
    bars.set_xticks(ticks, [days[i - 1].day.strftime("%d") for i in ticks])
    bars.set_xlabel("Delivery day in Oslo local time", color=SLATE, labelpad=9)
    _save(fig, path)


def draw_worst(day: Day, path: Path) -> None:
    """Show the weekly policy, its comparator and the hindsight bound on one day."""
    flat, weekly, hindsight = day.outcomes[0], day.weekly, day.outcomes[-1]
    reference = next((o for o in day.outcomes if o.name == "January"), flat)
    margin = weekly.cash - reference.cash
    benchmark = "flat generation" if reference is flat else "fixed January"
    slots = day.actual.intervals
    plant = day.actual.plant
    edges = range(len(slots) + 1)
    # The highest-priced interval where perfect information called for more output.
    missed = [
        i
        for i, (w, h) in enumerate(
            zip(weekly.schedule.steps, hindsight.schedule.steps, strict=True)
        )
        if h.power_mw > w.power_mw + 1e-7
    ]
    highlight = max(missed, key=lambda i: slots[i].price_per_mwh, default=None)
    summary = "Weekly dispatch matched the perfect-information schedule."
    if highlight is not None:
        i = highlight
        summary = (
            f"At {i:02d}:00 the price was {slots[i].price_per_mwh:,.2f} NOK/MWh. "
            f"The weekly plan generated {weekly.schedule.steps[i].power_mw:g} MW "
            f"and hindsight generated {hindsight.schedule.steps[i].power_mw:g} MW."
        )
    fig = Figure(figsize=(11, 8.7), dpi=160, facecolor="white")
    result = "Smallest gain over" if margin >= 0 else "Largest loss against"
    _header(
        fig,
        day.day.strftime("%d %B %Y"),
        f"{result} {benchmark}     {margin:+,.2f} NOK",
        summary,
    )
    price, power, storage = fig.subplots(3, 1, sharex=True)
    fig.subplots_adjust(left=0.09, right=0.965, top=0.755, bottom=0.105, hspace=0.69)
    for axis, title in (
        (price, "Price (NOK/MWh)"),
        (power, "Generation (MW)"),
        (storage, "Stored energy (MWh)"),
    ):
        _panel(axis, title)
        axis.grid(axis="x", color="#EDF1F5", lw=0.7)
        if highlight is not None:
            axis.axvspan(highlight, highlight + 1, color="#FBE5D6", zorder=0)
    for data, color, style, name in (
        (day.actual, INK, "-", "Realized"),
        (day.forecast, BLUE, "--", "Seven days earlier"),
    ):
        prices = [slot.price_per_mwh for slot in data.intervals]
        price.step(
            edges, [*prices, prices[-1]], where="post", color=color, ls=style, lw=2.1, label=name
        )

    # A dashed line over a solid line keeps both policies visible in shared hours.
    for run, label, color, style, layer in (
        (
            reference,
            reference.name,
            SLATE if reference is flat else RUST,
            ":",
            6 if reference is not flat else 3,
        ),
        (weekly, "Weekly", BLUE, "--", 5),
        (hindsight, "Hindsight", TEAL, "-", 4),
    ):
        steps = run.schedule.steps
        output = [step.power_mw for step in steps]
        stock = [plant.initial_m3, *(step.end_storage_m3 for step in steps)]
        line = {"color": color, "ls": style, "lw": 2.4, "zorder": layer}
        power.step(
            edges,
            [*output, output[-1]],
            where="post",
            label=f"{label}   {run.cash:,.0f} NOK",
            **line,
        )
        storage.plot(edges, [v * plant.mwh_per_m3 for v in stock], **line)

    for axis in (price, power):
        axis.legend(
            loc="lower right",
            bbox_to_anchor=(1, 1.07),
            ncols=3,
            borderaxespad=0,
            frameon=False,
            labelcolor=INK,
            handlelength=2.6,
            columnspacing=1.5,
        )
    turbine_mw = plant.max_flow_m3s * 3600 * plant.mwh_per_m3
    rating = min(turbine_mw, plant.max_power_mw) if plant.max_power_mw is not None else turbine_mw
    power.set_yticks([0, flat.schedule.steps[0].power_mw, rating])
    capacity = plant.capacity_m3 * plant.mwh_per_m3
    target = plant.terminal_m3 * plant.mwh_per_m3
    storage.set_title(
        f"Limits   0–{capacity:g} MWh      Closing target   {target:g} MWh",
        loc="right",
        size=10,
        color=SLATE,
        pad=12,
    )
    storage.set_yticks([capacity * i / 4 for i in range(5)])
    for bound in (0, capacity):
        storage.axhline(bound, color=SLATE, lw=1, zorder=1)
    storage.plot(edges[-1], target, "o", ms=7, color=INK, mec="white", zorder=6, clip_on=False)
    storage.set_xlim(0, edges[-1])
    ticks = edges[::3]
    storage.set_xticks(ticks, [f"{hour:02d}:00" for hour in ticks])
    storage.set_xlabel("Delivery hour in Oslo local time", color=SLATE, labelpad=9)
    _save(fig, path)


def draw_history(days: tuple[Day, ...], destination: Path) -> None:
    """Render a full-month comparison and the day with the lowest weekly gain."""
    _month(days, destination / "month.png")
    draw_worst(min(days, key=lambda d: d.gain_nok), destination / "worst-day.png")

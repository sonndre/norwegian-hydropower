"""Compare two NO3 windows with separate scales for sales and forecast scores."""

from decimal import Decimal
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.transforms import blended_transform_factory

from ..hydrology.figure import BLUE, INK, RULE, RUST, SLATE


def _metrics(summary):
    """Normalize by generation for cash and by verified hours for scores."""
    energy = Decimal(10_000 * summary["mwh"])
    if energy <= 0:
        raise ValueError("sales comparison requires positive generation")
    hours = Decimal(10_000 * summary["hours"])
    scenario, mean, fixed = (summary[k + "_ticks"] for k in ("scenario", "mean", "fixed"))
    sales = ((scenario - fixed) / energy, (scenario - mean) / energy, (mean - fixed) / energy)
    errors = (summary["crps_x2744"] / (2744 * hours), summary["point_ticks"] / hours)
    if min(errors) < 0:
        raise ValueError("CRPS must be nonnegative")
    return sales, errors


def _panel(fig, x, labels, pairs, *, signed):
    """Use zero as the baseline and a single scale for both windows in a panel."""
    ax = fig.add_axes((x + 0.145, 0.225, 0.184, 0.326))
    ax.set_axis_off()
    values = [float(v) for pair in pairs for v in pair] + [0]
    ax.set_xlim(min(values), max(values) if max(values) != min(values) else 1)
    ax.set_ylim(0, len(labels))
    ax.axvline(0, color=SLATE, lw=1.2, clip_on=False)
    transform = blended_transform_factory(fig.transFigure, ax.transData)
    for i, (name, pair) in enumerate(zip(labels, pairs, strict=True)):
        y = len(labels) - i - 0.5
        if i:
            ax.plot(
                [x, x + 0.434],
                [y + 0.5] * 2,
                color=RULE,
                lw=0.8,
                transform=transform,
                clip_on=False,
            )
        ax.text(x, y, name, va="center", color=INK, size=10.5, transform=transform)
        for number, shift, color in zip(pair, (0.58, -0.58), (RUST, BLUE), strict=True):
            center = y + shift * len(labels) * 0.105
            ax.barh(center, float(number), height=len(labels) * 0.09, color=color)
            if not number:
                ax.scatter(0, center, s=18, color=color, zorder=3, clip_on=False)
            text = f"{number:,.2f}"
            if signed:
                text = f"{number:+,.3f}" if number else "0.000"
            ax.text(
                x + 0.434,
                center,
                text.replace("-", "−"),
                ha="right",
                va="center",
                color=color,
                size=10.5,
                weight="bold",
                transform=transform,
            )


def draw(output: Path, diagnostics: dict) -> None:
    summer, winter = (diagnostics[k] for k in ("summer", "winter"))
    if [(d["days"], d["hours"]) for d in (summer, winter)] != [(112, 2664), (98, 2328)]:
        raise ValueError("unexpected observation windows")
    summer_sales, summer_errors = _metrics(summer)
    winter_sales, winter_errors = _metrics(winter)
    fig = Figure(figsize=(12, 6.5), dpi=160, facecolor="white")

    def label(x, y, text, color=INK, size=10.5, bold=False, align="left"):
        weight = "bold" if bold else "normal"
        fig.text(x, y, text, ha=align, va="center", color=color, size=size, weight=weight)

    label(0.05, 0.94, "NO3    /    TWO HISTORICAL WINDOWS", BLUE, 11, True)
    label(0.955, 0.94, "Synthetic 10 MW plant", SLATE, align="right")
    label(0.05, 0.847, "Did accounting for price uncertainty improve scheduling?", INK, 19.5, True)
    label(
        0.05, 0.762, "■   Upper bars    /    1 May – 20 Aug 2024    ·    112 days", RUST, 10.5, True
    )
    label(
        0.52,
        0.762,
        "■   Lower bars    /    16 Dec 2024 – 23 Mar 2025    ·    98 days",
        BLUE,
        10.5,
        True,
    )
    label(0.05, 0.657, "Gross sales difference   ·   NOK/MWh", INK, 12, True)
    label(0.05, 0.597, "Above zero, the first policy earns more.", SLATE)
    label(0.52, 0.657, "Forecast score (CRPS)   ·   NOK/MWh", INK, 12, True)
    label(0.52, 0.597, "Lower scores indicate better forecasts.", SLATE)
    _panel(
        fig,
        0.05,
        ("Scenario − Fixed", "Scenario − Mean", "Mean − Fixed"),
        list(zip(summer_sales, winter_sales, strict=True)),
        signed=True,
    )
    _panel(
        fig,
        0.52,
        ("Scenario", "Mean"),
        list(zip(summer_errors, winter_errors, strict=True)),
        signed=False,
    )

    fig.add_artist(Line2D([0.05, 0.955], [0.18] * 2, color=RULE, lw=0.9))
    label(
        0.05,
        0.12,
        "CRPS compares the scenario distribution and the single mean estimate with the next Blend forecast, hour by hour.",
        SLATE,
        10,
    )
    label(
        0.05,
        0.059,
        "Gross sales exclude costs. These two samples alone cannot establish a seasonal effect.",
        SLATE,
        10,
    )
    FigureCanvasAgg(fig).print_png(
        output / "comparison.png", metadata={"Software": "NO3 forecast updates"}
    )

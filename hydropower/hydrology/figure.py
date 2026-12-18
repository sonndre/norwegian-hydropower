"""Daily inflow at the busiest point of the record and spill over the full horizon."""

from datetime import date
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, StrMethodFormatter
from matplotlib.transforms import blended_transform_factory

INK, SLATE, RULE = "#142F46", "#51667A", "#D9E2E9"
BLUE, TEAL, RUST = "#2459AC", "#007467", "#B54418"


def draw(daily: list[dict], totals: list[dict], path: Path) -> None:
    """Show the largest daily input at 32 MWh and compare all storage capacities."""
    rows = sorted(totals, key=lambda row: row["capacity_mwh"])
    primary = next(row for row in rows if row["capacity_mwh"] == 32)
    peak = max(range(len(daily)), key=lambda i: daily[i]["inflow_mwh"])
    first = max(0, min(peak - 6, len(daily) - 13))
    window = daily[first : first + 13]
    days = [date.fromisoformat(r["date"]) for r in window]
    peak_day = days[peak - first]
    inflow = [float(r["inflow_mwh"]) for r in window]
    spill = [float(r["spill_mwh"]) for r in window]
    retained = [a - b for a, b in zip(inflow, spill, strict=True)]

    fig = Figure(figsize=(12, 6.1), dpi=160, facecolor="white")
    period = f"{daily[0]['date'][:4]}–{daily[-1]['date'][:4]}"
    fig.text(0.05, 0.94, f"BULKEN    /    {period}", color=BLUE, size=11, weight="bold")
    fig.text(
        0.955,
        0.94,
        "Historical discharge   ·   Synthetic reservoir",
        color=SLATE,
        ha="right",
    )
    fig.text(
        0.05,
        0.85,
        "How much inflow bypasses a 10 MW turbine?",
        color=INK,
        size=20,
        weight="bold",
    )
    fig.text(
        0.05,
        0.785,
        f"With 32 MWh of storage, the model generates {float(primary['generation_mwh']):,.0f} MWh "
        f"from {float(primary['inflow_mwh']):,.0f} MWh of scaled inflow.",
        size=12,
        color=SLATE,
    )

    left = fig.add_axes((0.08, 0.245, 0.39, 0.33))
    right = fig.add_axes((0.595, 0.245, 0.172, 0.33))
    for ax in (left, right):
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=7, labelsize=10, colors=SLATE)

    fig.text(
        0.05,
        0.68,
        f"32 MWh storage   ·   Peak inflow on {peak_day.day} {peak_day:%b %Y}",
        color=INK,
        size=12,
        weight="bold",
    )
    x = range(len(days))
    left.set_axisbelow(True)
    left.grid(axis="y", color=RULE, lw=0.8)
    left.bar(x, retained, color=TEAL, width=0.72, label="Used or stored")
    left.bar(x, spill, bottom=retained, color=RUST, width=0.72, label="Bypass")
    left.axhline(240, color=INK, lw=1.35, ls="--", label="240 MWh limit")
    left.set_ylim(0, 1.22 * max(240, max(inflow)))
    left.set_xlim(-0.6, len(days) - 0.4)
    left.yaxis.set_major_locator(MaxNLocator(nbins=4))
    left.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    ticks = range(0, len(days), 3)
    left.set_xticks(ticks, [f"{days[i].day} {days[i]:%b}" for i in ticks])
    left.annotate(
        f"{max(inflow):,.0f} MWh",
        (peak - first, max(inflow)),
        xytext=(0, 5),
        textcoords="offset points",
        ha="center",
        color=INK,
        weight="bold",
    )
    left.legend(
        loc="lower center",
        bbox_to_anchor=(0.48, 1.03),
        ncols=3,
        frameon=False,
        fontsize=9.5,
        handlelength=1.5,
        handletextpad=0.5,
        columnspacing=1.3,
        labelcolor=SLATE,
    )

    fig.text(
        0.52,
        0.68,
        f"Minimum bypass over {len(daily):,} days",
        color=INK,
        size=12,
        weight="bold",
    )
    for xpos, label in ((0.58, "Storage"), (0.869, "Bypass"), (0.955, "Of inflow")):
        fig.text(xpos, 0.61, label, ha="right", color=SLATE, size=10)
    right.set_axis_off()
    right.set_ylim(len(rows) - 0.5, -0.5)
    right.set_xlim(0, max(1, max(float(r["spill_mwh"]) for r in rows)))
    row_position = blended_transform_factory(fig.transFigure, right.transData)
    for i, row in enumerate(rows):
        volume = float(row["spill_mwh"])
        main = row["capacity_mwh"] == 32
        right.barh(i, volume, height=0.59, color=RUST, alpha=1 if main else 0.58)
        for xpos, label in (
            (0.58, f"{float(row['capacity_mwh']):g} MWh"),
            (0.869, f"{volume:,.0f} MWh"),
            (0.955, f"{float(row['spill_pct']):.2f}%"),
        ):
            right.text(
                xpos,
                i,
                label,
                transform=row_position,
                va="center",
                ha="right",
                color=INK,
                size=10,
                weight="bold" if main else "normal",
            )

    reduction = float(primary["spill_mwh"]) - float(rows[-1]["spill_mwh"])
    if reduction >= 1:
        fig.text(
            0.52,
            0.193,
            f"Raising storage from 32 to {float(rows[-1]['capacity_mwh']):g} MWh "
            f"cuts bypass by {reduction:,.0f} MWh.",
            color=INK,
            size=10,
        )
    fig.text(
        0.05,
        0.106,
        "Each 24-hour block can generate up to 240 MWh. All reservoirs start and finish empty.",
        color=SLATE,
        size=10,
    )
    fig.text(
        0.05,
        0.055,
        "NVE   ·   Bulken 62.5.0.1050.51   ·   July 2026 series   ·   Scaled to a 4 MW mean in 1991–2020.",
        color=SLATE,
        size=9.5,
    )
    FigureCanvasAgg(fig).print_png(path, metadata={"Software": "Hydrology study"})

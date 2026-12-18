"""Offline illustration of the four-hour forecast experiment."""

from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .experiment import Outcome
from .model import Case


def draw(forecast: Case, realized: Case, policies: tuple[Outcome, ...], destination: Path) -> None:
    """Compare prices, scheduled output and stored energy for the verified policies."""
    edges = [forecast.intervals[0].start, *(slot.end for slot in forecast.intervals)]
    ink, muted, orange, teal = "#162F49", "#53667A", "#B54711", "#00766E"
    fig = Figure(figsize=(10, 8), dpi=160, facecolor="white")
    canvas = FigureCanvasAgg(fig)
    price, power, storage = fig.subplots(3, 1, sharex=True)
    fig.subplots_adjust(left=0.085, right=0.96, bottom=0.09, top=0.79, hspace=0.68)
    fig.text(0.085, 0.935, "Hydropower dispatch", size=19, weight="bold", color=ink)
    fig.text(0.96, 0.94, "Synthetic four-hour example  ·  UTC", ha="right", color=muted)

    runs = {run.name: run for run in policies}
    gap = runs["Hindsight"].cash - runs["Forecast"].cash
    differences = [
        chosen.energy_mwh - best.energy_mwh
        for chosen, best in zip(
            runs["Forecast"].schedule.steps, runs["Hindsight"].schedule.steps, strict=True
        )
    ]
    extra = [i for i, diff in enumerate(differences, 1) if diff > 1e-7]
    missing = [i for i, diff in enumerate(differences, 1) if diff < -1e-7]
    subtitle = f"The gap to hindsight is {gap:g} NOK."
    if len(extra) == len(missing) == 1:
        subtitle = f"The forecast favours hour {extra[0]} over hour {missing[0]}. " + subtitle
    fig.text(
        0.085,
        0.888,
        subtitle,
        size=12,
        color=ink,
    )

    for case, name, color, style in (
        (realized, "Realized", ink, "-"),
        (forecast, "Forecast", orange, "--"),
    ):
        values = [slot.price_per_mwh for slot in case.intervals]
        price.step(
            edges, [*values, values[-1]], where="post", color=color, ls=style, lw=2.5, label=name
        )

    # Dashed forecast over solid hindsight keeps both visible when they coincide.
    styles = {
        "Flat": (muted, ":", 3),
        "Forecast": (orange, "--", 4),
        "Hindsight": (teal, "-", 2),
    }
    for run in policies:
        color, style, order = styles[run.name]
        steps = run.schedule.steps
        output = [step.power_mw for step in steps]
        volume = [forecast.plant.initial_m3, *(step.end_storage_m3 for step in steps)]
        energy = [v * forecast.plant.mwh_per_m3 for v in volume]
        line = {"color": color, "ls": style, "lw": 2.7, "zorder": order}
        power.step(
            edges,
            [*output, output[-1]],
            where="post",
            label=f"{run.name}  {run.cash:g} NOK",
            **line,
        )
        storage.plot(edges, energy, **line)

    for axis, title in (
        (price, "Price (NOK/MWh)"),
        (power, "Generation (MW)"),
        (storage, "Stored energy (MWh)"),
    ):
        axis.set_title(title, loc="left", fontsize=12, color=ink, weight="bold", pad=12)
        axis.spines[:].set_visible(False)
        axis.tick_params(length=0, pad=8, colors=muted, labelsize=10)
        axis.set_axisbelow(True)
        axis.grid(color="#D4DFE7", linewidth=0.8)
        axis.margins(x=0, y=0.12)
        for hours, color in ((extra, "#FFF1E6"), (missing, "#E1F4F0")):
            for hour in hours:
                axis.axvspan(edges[hour - 1], edges[hour], color=color, zorder=0)
    for axis in (price, power):
        axis.legend(
            loc="lower right",
            bbox_to_anchor=(1, 1.07),
            ncols=3,
            borderaxespad=0,
            handlelength=2.7,
            columnspacing=1.5,
            frameon=False,
            labelcolor=ink,
        )
    capacity = forecast.plant.capacity_m3 * forecast.plant.mwh_per_m3
    storage.set_yticks([capacity * i / 4 for i in range(5)])
    storage.set_xticks(edges, [edge.strftime("%H:%M") for edge in edges])
    canvas.print_png(destination, metadata={"Software": "Hydropower simulator"})

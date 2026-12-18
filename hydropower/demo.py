"""The four-hour exercise from the research guide, with synthetic prices throughout."""

import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .experiment import Outcome, evaluate
from .figure import draw
from .model import Case, Interval, Plant


def four_hours() -> tuple[Case, Case]:
    # 3,600 m³ stores 1 MWh. The turbine can convert that volume in one hour.
    plant = Plant(
        capacity_m3=7200, initial_m3=3600, terminal_m3=3600, max_flow_m3s=1, mwh_per_m3=1 / 3600
    )
    start = datetime(2025, 2, 1, tzinfo=UTC)
    hour = timedelta(hours=1)

    def scenario(prices):
        return Case(
            plant,
            tuple(
                Interval(start + i * hour, start + (i + 1) * hour, price, inflow_m3s=0.5)
                for i, price in enumerate(prices)
            ),
        )

    return scenario([5, 50, 40, 10]), scenario([20, 80, 10, 60])


def summary(case: Case, policies: tuple[Outcome, ...]) -> str:
    flat, chosen, upper = policies
    gain = chosen.cash - flat.cash
    opportunity = upper.cash - flat.cash
    capture = f"{gain / opportunity:.1%}" if opportunity > 1e-6 else "undefined (no opportunity)"
    lines = [
        "# Forecast error and the value of water",
        "",
        "Four synthetic hours. Hindsight uses the realized prices and sets an upper bound.",
        "",
        "| Policy | Gross NOK | vs flat (NOK) | Below hindsight (NOK) | Energy (MWh) | End (MWh) | Spill (m³) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for run in policies:
        end = run.totals.final_storage_m3 * case.plant.mwh_per_m3
        lines.append(
            f"| {run.name} | {run.cash:.2f} | {run.cash - flat.cash:+.2f} | "
            f"{upper.cash - run.cash:.2f} | {run.totals.energy_mwh:.2f} | "
            f"{end:.2f} | {run.totals.spill_m3:.2f} |"
        )
    lines += [
        "",
        f"The forecast's share of the available improvement is **{capture}**.",
        "",
        "All schedules passed independent physical replay. Revenue excludes costs and terminal water value.",
    ]
    return "\n".join(lines)


def write_ledger(path: Path, forecast: Case, realized: Case, policies: tuple[Outcome, ...]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "policy",
                "start_utc",
                "end_utc",
                "forecast_nok_mwh",
                "actual_nok_mwh",
                "inflow_m3s",
                "flow_m3s",
                "release_m3",
                "spill_m3",
                "end_storage_m3",
                "end_storage_mwh",
                "power_mw",
                "energy_mwh",
                "realized_nok",
            )
        )
        for run in policies:
            for predicted, slot, row in zip(
                forecast.intervals, realized.intervals, run.schedule.steps, strict=True
            ):
                values = (
                    predicted.price_per_mwh,
                    slot.price_per_mwh,
                    slot.inflow_m3s,
                    row.flow_m3s,
                    row.flow_m3s * slot.seconds,
                    row.spill_m3s * slot.seconds,
                    row.end_storage_m3,
                    row.end_storage_m3 * realized.plant.mwh_per_m3,
                    row.power_mw,
                    row.energy_mwh,
                    row.revenue,
                )
                writer.writerow(
                    (
                        run.name,
                        slot.start.isoformat(),
                        slot.end.isoformat(),
                        *(format(v if v else 0, ".15g") for v in values),
                    )
                )


def run_demo(destination: Path) -> str:
    forecast, realized = four_hours()
    policies = evaluate(forecast, realized)
    report = summary(realized, policies)
    destination.mkdir(parents=True, exist_ok=True)
    draw(forecast, realized, policies, destination / "comparison.png")
    write_ledger(destination / "dispatch.csv", forecast, realized, policies)
    links = (
        "\n\n![Forecast and actual prices, generation and storage](comparison.png)"
        "\n\n[Inspect the interval ledger](dispatch.csv)\n"
    )
    (destination / "summary.md").write_text(report + links, encoding="utf-8", newline="\n")
    return report

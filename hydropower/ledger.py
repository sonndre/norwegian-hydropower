"""Shared daily and hourly audit records for the NO5 experiments."""

import csv
from math import fsum

from .prices import OSLO


def write_csv(path, rows):
    rows = iter(rows)
    first = next(rows)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=first.keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerow(first)
        writer.writerows(rows)


def hourly_rows(days):
    for d in days:
        factor = d.actual.plant.mwh_per_m3
        opening = d.actual.plant.initial_m3 * factor
        for i, slot in enumerate(d.actual.intervals):
            row = {
                "date_oslo": d.day,
                "start_oslo": slot.start.astimezone(OSLO).isoformat(),
                "start_utc": slot.start.isoformat(),
                "end_utc": slot.end.isoformat(),
                "duration_h": slot.seconds / 3600,
                "cutoff_oslo": d.cutoff.isoformat(),
                "source_start_utc": d.source_starts[i].isoformat(),
                "forecast_nok_mwh": f"{d.forecast.intervals[i].price_per_mwh:.2f}",
                "actual_nok_mwh": f"{slot.price_per_mwh:.2f}",
            }
            for outcome in d.outcomes:
                steps = outcome.schedule.steps
                step = steps[i]
                name = outcome.name.lower()
                start = steps[i - 1].end_storage_m3 * factor if i else opening
                row[f"{name}_mw"] = step.power_mw or 0
                row[f"{name}_mwh"] = step.energy_mwh or 0
                row[f"{name}_open_mwh"] = start or 0
                row[f"{name}_close_mwh"] = step.end_storage_m3 * factor or 0
                row[f"{name}_nok"] = f"{step.revenue or 0:.2f}"
            yield row


def daily_rows(days):
    for d in days:
        row = {
            "date_oslo": d.day,
            "cutoff_oslo": d.cutoff.isoformat(),
            "forecast_source_date": " / ".join(
                sorted({t.astimezone(OSLO).date().isoformat() for t in d.source_starts})
            ),
            "hours": len(d.actual.intervals),
        }
        plant = d.actual.plant
        for outcome in d.outcomes:
            name = outcome.name.lower()
            row[f"{name}_nok"] = f"{outcome.cash:.2f}"
            row[f"{name}_mwh"] = outcome.totals.energy_mwh
            row[f"{name}_open_mwh"] = plant.initial_m3 * plant.mwh_per_m3
            row[f"{name}_close_mwh"] = outcome.totals.final_storage_m3 * plant.mwh_per_m3
            # compare() rejects every other solver exit before creating an outcome.
            row[f"{name}_status"] = "verified_rule" if name in ("flat", "january") else "optimal"
            stock = plant.initial_m3
            residual = 0.0
            for slot, step in zip(d.actual.intervals, outcome.schedule.steps, strict=True):
                stock += slot.inflow_m3s * slot.seconds - step.energy_mwh / plant.mwh_per_m3
                residual = max(residual, abs(stock - step.end_storage_m3))
            row[f"{name}_max_stock_error_m3"] = residual
        planned = fsum(
            p.price_per_mwh * s.energy_mwh
            for p, s in zip(d.forecast.intervals, d.weekly.schedule.steps, strict=True)
        )
        row["weekly_planned_nok"] = f"{planned:.2f}"
        row["weekly_vs_flat_nok"] = f"{d.gain_nok:.2f}"
        row["hindsight_vs_flat_nok"] = f"{d.opportunity_nok:.2f}"
        row["hindsight_vs_weekly_nok"] = f"{d.opportunity_nok - d.gain_nok:.2f}"
        for outcome in d.outcomes:
            if outcome.name == "January":
                row["january_vs_flat_nok"] = f"{outcome.cash - d.outcomes[0].cash:.2f}"
                row["weekly_vs_january_nok"] = f"{d.weekly.cash - outcome.cash:.2f}"
        yield row

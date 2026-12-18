"""Build a portable exercise and auditable numerical evidence from the same solutions."""

from pathlib import Path

from .inflow import example, experiment, lab_plans
from .inflow_model import Comparison, Problem
from .inflow_review import render_lab
from .inflow_verify import verify_comparison
from .walk_ledger import write_csv


def ledger(problem: Problem, result: Comparison):
    """The market ledger is separate from the turbine's physical energy account."""
    verify_comparison(problem, result)
    for name in ("mean", "optimal", "perfect"):
        for s, b in zip(problem.scenarios, getattr(result, name).branches, strict=True):
            k = s.case.plant.mwh_per_m3
            for i, (t, r) in enumerate(zip(s.case.intervals, b.schedule.steps, strict=True)):
                q = b.commitment[i]
                forward = q * t.price_per_mwh
                generation = r.flow_m3s * t.seconds * k
                missing = max(0, q - generation)
                extra = max(0, generation - q)
                cost = problem.buy[i] * missing
                credit = problem.sell[i] * extra
                yield {
                    "policy": name,
                    "scenario": s.name,
                    "probability": s.probability,
                    "hour": i + 1,
                    "inflow_mwh": t.inflow_m3s * t.seconds * k,
                    "commitment_mwh": q or 0,
                    "generation_mwh": generation or 0,
                    "closing_mwh": r.end_storage_m3 * k or 0,
                    "bypass_mwh": r.spill_m3s * t.seconds * k or 0,
                    "overflow_mwh": 0,
                    "shortfall_mwh": missing,
                    "surplus_mwh": extra,
                    "forward_nok": forward or 0,
                    "shortfall_cost_nok": cost or 0,
                    "surplus_credit_nok": credit or 0,
                    "net_nok": forward - cost + credit or 0,
                }


def _probabilities(plans):
    for percent, p in enumerate(plans):
        yield {
            "dry_percent": percent,
            **{f"{name}_h{i}": q for name in ("mean", "optimal") for i, q in enumerate(p[name], 1)},
            **{key: p[key] for key in ("mean_nok", "optimal_nok", "perfect_nok")},
        }


def _summary(result: Comparison) -> str:
    def line(label, policy):
        amounts = " | ".join(f"{b.net_nok:,.2f}" for b in policy.branches)
        return f"| {label} | {amounts} | {policy.expected_nok:,.2f} |"

    return "\n".join(
        [
            "# How much electricity should the plant promise?",
            "",
            "[Open the interactive exercise](index.html) · [Model and proof](../../docs/inflow.md) · [Hourly ledger](ledger.csv) · [Probability experiment](probability.csv)",
            "",
            "**Synthetic two-hour example.** Make one commitment before learning the inflow. The plant can then adapt its releases. All amounts below are NOK after pricing surpluses and shortfalls.",
            "",
            "| Contract in MWh | Dry (25%) | Normal (50%) | Wet (25%) | Expected NOK |",
            "|---|---:|---:|---:|---:|",
            line("Mean inflow · 0.5 then 2", result.mean),
            line("Stochastic · 0 then 1", result.optimal),
            line("Perfect information · varies", result.perfect),
            "",
            f"Planning for the three scenarios improves expected settlement by **{result.vss:.2f} NOK**. Knowing the scenario before making a promise would add another **{result.evpi:.2f} NOK**.",
            "",
            f"The deterministic mean-inflow calculation gives {result.mean_plan.expected_nok:.2f} NOK if the average inflow arrives exactly. Repricing its actual contract under the three possible inflows gives {result.mean.expected_nok:.2f} NOK in expectation. The dry branch alone incurs 230 NOK in buybacks against 225 NOK of contracted sales.",
            "",
            "The second MWh promised in hour two is worth 20 NOK extra if water is plentiful and costs 80 NOK if it is dry. At 20% dry probability every second-hour commitment from 1 through 2 MWh is equally good with zero promised in hour one. Try 19%, 20% and 21% in the exercise.",
            "",
            "The wet branch generates 4 MWh and routes 1 MWh-equivalent through a controlled bypass. Every scenario finishes with 1 MWh in storage. Prices, probabilities, flows and settlement terms are invented. This is a teaching case, with no inference about live bids or profitability.",
            "",
        ]
    )


def run_inflow(folder: Path) -> str:
    problem = example()
    result = experiment(problem)
    plans = lab_plans()
    rows = list(ledger(problem, result))
    text = _summary(result)
    folder.mkdir(exist_ok=True, parents=True)
    write_csv(folder / "ledger.csv", rows)
    write_csv(folder / "probability.csv", _probabilities(plans))
    render_lab(folder, plans)
    (folder / "summary.md").write_text(text, encoding="utf-8", newline="\n")
    return text

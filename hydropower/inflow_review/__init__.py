"""Bundle the offline two-hour inflow lesson and its reference decisions."""

import json
from pathlib import Path


def render_lab(destination: Path, plans: list[dict] | None = None) -> None:
    """Write one HTML file with the precomputed reference plans for each whole percent."""
    if plans is None:
        from ..inflow import lab_plans

        plans = lab_plans()
    if len(plans) != 101:
        raise ValueError("Expected dry probabilities from 0% through 100%")
    payload = json.dumps(plans, allow_nan=False, separators=(",", ":"))
    template = Path(__file__).with_name("lab.html").read_text(encoding="utf-8")
    page = template.replace("/* PLANS */", payload.replace("<", "\\u003c"))
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "index.html").write_text(page, encoding="utf-8", newline="\n")

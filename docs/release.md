# Reproduce the public edition

[Overview](../README.md) · [Input sources](../DATA-SOURCES.md) · [Model and assumptions](water.md) · [Frozen comparison](../studies/no3-dependence-v1.json)

## Without an installation

[Open the live demo](https://sonndre.github.io/norwegian-hydropower/) or open `docs/index.html` locally with JavaScript enabled. Change today’s offer or the chance of two high prices. Expand **Outcomes and decision rule** to check the four probabilities and the break-even point.

Follow **Norwegian case study** to compare policies over three historical windows. Choose a window and two schedules, then inspect a period using the slider, the arrow buttons or the gain and loss shortcuts. Expand **Daily generation and sales** to see the numbers behind a bar. You can use Tab to reach the controls, arrow keys to adjust sliders and Enter or Space to open the calculations.

The same evidence is available as text in the [summer](../results/water/summary.md), [winter](../results/winter/summary.md) and [forecast dependence](../results/dependence/summary.md) reports. The [NO5 pilot](../results/no5-2025-02/summary.md) and [six-month holdout](../results/no5-2025-04-09/summary.md) use daily storage targets.

## Check the daily records

From the repository root, run the following with Python 3.12–3.14. No data downloads or installed packages are needed.

```sh
python -S verify_portfolio.py
python -S -m unittest tests.test_replay tests.test_verify_portfolio tests.test_showcase -v
```

The [independent calculation](../verify_portfolio.py) reads eight CSVs. It checks opening stock, continuity, daily water conservation, the first date on which paired stocks agree again, quantities sold and cash differences. Expect 343 days, 483 matched periods and 10 policy comparisons. The daily check takes reported cash as input. It cannot certify hourly optimality or reprice the schedules.

## Run the optimizer and regenerate the demo

We used Python 3.14. The initial [uv](https://docs.astral.sh/uv/) sync requires the locked packages in a local cache or an internet connection. The subsequent commands work offline.

```sh
uv sync --locked --python 3.14
uv run --locked --offline python -m unittest discover
uv run --locked --offline python -m hydropower demo
uv run --locked --offline python -m hydropower inflow
uv run --locked --offline python -m hydropower.showcase
uv run --locked --offline ruff check .
uv run --locked --offline ruff format --check .
```

Open `build/showcase/index.html`. The [embedding tests](../tests/test_showcase.py) require the page to match the included version byte for byte. [Demo](../demo/summary.md) should report 85, 90 and 140 NOK. [Inflow](../results/inflow/summary.md) should report 153.75, 175 and 200 NOK. Both cases are synthetic.

The JavaScript checks use Node.js built-ins. They verify all 483 displayed periods against the CSVs, the January storage shift, the embedded example and 6,171 combinations of prices and probabilities.

```sh
node tests/test_showcase_browser.cjs
node tests/test_pairing_browser.cjs
```

## Optional historical reconstruction

The eight [input manifests](../DATA-SOURCES.md) preserve the original URLs, times and SHA-256 digests. A fresh checkout contains no provider responses. Start by checking what is missing.

```sh
python -S restore_prices.py --study dependence
```

This only inventories local files. To import from an existing archive, use `python -S restore_prices.py --study dependence --from-dir PATH_TO_DATA`, where the folder contains `no3-dependence/history/` and `no3-dependence/day-ahead/`. Alternatively, the following **explicitly contacts the provider** for missing days. It waits a second between requests. Rerun to resume. Each response must match the historical hash before it can be saved. A corrected, removed or reformatted observation can make an exact replay unavailable. Keep the pinned digests intact.

```sh
python -S restore_prices.py --study dependence --download
uv run --locked --offline python -m hydropower dependence
uv run --locked --offline python -m unittest tests.audit_dependence tests.audit_dependence_replay tests.audit_dependence_scores tests.audit_dependence_report
```

For each additional case, replace `dependence` in the restore and simulator commands with the study name below. The count includes history days. Use the default output folders for the independent audits.

| Study | Inputs | Generated report |
|---|---:|---|
| `backtest` | 35 days | `build/no5-2025-02/` |
| `holdout` | 191 days | `build/no5-2025-04-09/` |
| `water` | 478 days | `build/water/` |
| `winter` | 625 days including the summer reference | `build/winter/` and `build/water/` |
| `dependence` | 182 days | `build/dependence/` |

The summer run checks the complete earlier archive before using its final 49 days. The winter command rebuilds the summer CSVs and checks them against the original [run record](../results/water/run.json). To audit all five cases, restore and run `backtest`, `holdout`, `winter` and `dependence`, then execute the following.

```sh
uv run --locked --offline python -m unittest discover -s tests -t . -p "audit_*.py"
```

The hourly audits use the restored inputs and generated outputs. They include an [independent linear program](../tests/audit_water_lp.py), [price reconstruction](../tests/audit_water_forecasts.py), [inventory and cash replay](../tests/audit_water_ledger.py) and [score calculations](../tests/audit_dependence_scores.py). Compare the generated daily CSVs with `results/`. The public Markdown summaries omit links to private hourly files. Original run records retain the hashes of the full outputs where available. Image rendering and solver tie choices can vary by platform.

## Boundaries

The historical simulations assume a price-taking plant, constant conversion, steady inflow, no ramp limits and no costs. Separate [synthetic ramp tests](../tests/test_ramp_examples.py) exercise feasibility between quarter-hour boundaries. They do not enter the historical results. The scores for NO3 target the next forecast revision. Revenue uses delivery prices. All windows have been examined and cannot serve as fresh validation samples.

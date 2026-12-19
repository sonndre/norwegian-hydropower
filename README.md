# Norwegian hydropower under uncertainty

**[Open the interactive demo →](https://sonndre.github.io/norwegian-hydropower/)** · [På norsk](LES-MEG.md) · [Worked example](docs/dependence.md) · [Reproduce the results](docs/release.md) · [Data sources](DATA-SOURCES.md)

**When is it worth saving water for tomorrow?** This Python simulator schedules a fictional 10 MW hydropower plant using historical Norwegian electricity prices. Each policy commits today's production before seeing delivery prices. A separate calculation checks how much water it used and what the electricity sold for.

In a **133-day test in central Norway (NO3)**, Scenario kept each 24-hour price path intact. Shuffled rearranged the same 14 forecast prices within each hour. Scenario earned **5,154.74 NOK more** than Shuffled. A simple rule that kept 4 MWh in storage overnight earned **16,168.40 NOK more** than Scenario. All three sold 12,768 MWh.

![Cumulative difference in simulated gross sales in central Norway (NO3), 19 May–28 September 2025. At equal reservoir levels, Scenario trailed Shuffled by 642.40 NOK on 18 July and finished 5,154.74 NOK ahead.](results/dependence/comparison.png)

The chart updates whenever both schedules leave the same amount of water in the reservoir.

## Try it in a minute

[Launch the demo](https://sonndre.github.io/norwegian-hydropower/) in your browser. It runs without an account, installation or API key.

1. Sell 1 MWh now for 60 NOK or wait? Switch from **Peaks together** to **Peaks apart**. The expected value of waiting rises from 50 to 100 NOK. Each future hour still averages 50.
2. Follow **Norwegian case study** and select **May–Sep 2025**. Open **Daily generation and sales**. In the first two days, moving 4 MWh three hours earlier gained **4 × (343.12 − 33.74) = 1,237.52 NOK**. [Check both schedules](docs/dependence.md).
3. Select **Winter 2024–25** and **Largest loss**. The loss on 28–29 January exceeded the entire winter deficit. [See how the other days offset it](docs/winter.md).

**Offline option.** Choose **Code → Download ZIP** on GitHub, extract the archive and open `docs/index.html` with JavaScript enabled.

## Explore the evidence

| Question | Evidence |
|---|---|
| Can a simple forecast beat a fixed schedule? | In western Norway (NO5), [Weekly beat January by 132,835.22 NOK](results/no5-2025-04-09/summary.md) over six months. May alone contributed 83,823.38 NOK. |
| Does better forecast accuracy imply higher sales? | In [winter in NO3](results/winter/summary.md), the scenarios scored 11.4% better than the mean on the next forecast update and earned 4,506.60 NOK less. |
| How can a model prevent hindsight from leaking into a decision? | Review the [saved opening decision](studies/no3-dependence-presaved.json), [forecast inputs](hydropower/forecast.py), [two-day optimization](hydropower/water/model.py) and [independent dispatch audit](tests/audit_dependence_replay.py). |
| How much should a producer promise before it knows the inflow? | Try the [synthetic contract exercise](results/inflow/index.html). Compare a [two-stage linear program](hydropower/inflow.py) with its [independent certificate](hydropower/inflow_verify.py). |

## Check the numbers

Run from the project root with Python 3.12–3.14. These checks use only the standard library.

```sh
python -S verify_portfolio.py
python -S -m unittest tests.test_replay -v
```

The first command checks daily water balances and gross sales differences across **343 days, 10 comparisons and 483 matched periods**. A period ends as soon as both policies hold the same water again. This prevents mistaking a drawdown of inventory for an improvement. The second command tests the physical replay against deliberately invalid schedules.

To run the optimizer with SciPy and HiGHS, install [uv](https://docs.astral.sh/uv/) and run the [four-hour example](demo/summary.md).

```sh
uv sync --locked --python 3.14
uv run --locked --offline python -m hydropower demo
uv run --locked --offline python -m unittest discover
```

[Reproduction guide](docs/release.md) · [Numerical checks](tests/test_oracle.py) · [Solver](hydropower/solver.py) · [Water and cash replay](hydropower/verify.py)

## Scope

Historical results are simulated gross sales before costs. The plant has constant conversion efficiency, steady inflow and a 32 MWh reservoir. Hindsight sets a ceiling. Results depend on the sample and assumptions. No live orders were placed. The public edition includes aggregate results, frozen rules and input hashes. [Restoring the original prices](docs/release.md) is optional and required for hourly repricing.

I used an AI-assisted workflow for coding, testing, analysis and documentation.

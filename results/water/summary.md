# Is it worth planning for tomorrow’s forecast to change?

[Assumptions and proof](../../docs/water.md) · [Frozen rules](../../studies/no3-water-v1.json) · [First schedules](../../studies/no3-water-presaved.json)

**The fixed target won this test.** Over 112 days in NO3, Scenario earned **12,650.78 NOK less** than Fixed (0.436%). Every strategy sold 10,752 MWh. Each began and ended with 16 MWh in the same synthetic reservoir.

![Cumulative gross sales differences and the cost and value of each extra MWh](comparison.png)

## Gross sales from 1 May to 20 August 2024

| Schedule | Overnight rule | Gross NOK |
|---|---|---:|
| Fixed | Keep the earlier study’s 4 MWh target | 2,904,260.62 |
| Mean | Plan tomorrow at one forecast | 2,893,795.74 |
| Scenario | Adapt tomorrow’s plan to 14 possible revisions | 2,891,609.84 |
| Perfect information | Know all prices before the study starts | 3,106,148.42 |

Only the first day of each plan was binding. The last day had a compulsory closing stock. The two rolling models used exactly the same average forecast prices. Scenario chose a different target on 26 of 111 decisions when starting both calculations with Scenario’s water.

## Wait until the water balances agree

A schedule that sells more today can finish with less water. Cut the comparison whenever the pair reaches the same stock. Count each delivery exactly once within a pair. These periods can differ in length and depend on the decisions.

| Gross sales difference | NOK | Periods | Ahead | Behind | Equal |
|---|---:|---:|---:|---:|---:|
| Scenario minus Fixed | −12,650.78 | 32 | 5 | 17 | 10 |
| Scenario minus Mean | −2,185.90 | 86 | 5 | 12 | 69 |
| Mean minus Fixed | −10,464.88 | 34 | 7 | 17 | 10 |

The cumulative chart shows cash alone. Its intermediate points can have different water balances. Every midnight choice was unique. Equally good hourly schedules also gave the same primary cash difference.

## Try one decision

On **2024-07-13**, the earliest largest disagreement, Scenario kept 12 MWh and Mean would keep 4 MWh from the same opening. The estimated gain in the two-day plan was **62.37 NOK**. The realized result needs the whole matched period. [Follow the four days and a losing example](../../docs/water.md).

The study uses historical prices, a fictional 10 MW turbine and constant inflow. Gross sales exclude costs and imbalances. The 14 past forecast changes are illustrative scenarios. This one period cannot establish a general ranking.

[Daily ledger](daily.csv) · [Paired periods](periods.csv) · [Totals](totals.csv) · [File hashes](run.json)

[Rebuild the hourly files](../../docs/release.md) from the original inputs. The run record describes the full research output. This page is abridged for the public edition.

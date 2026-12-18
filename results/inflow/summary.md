# How much electricity should the plant promise?

[Open the interactive exercise](index.html) · [Model and proof](../../docs/inflow.md) · [Hourly ledger](ledger.csv) · [Probability experiment](probability.csv)

**Synthetic two-hour example.** Make one commitment before learning the inflow. The plant can then adapt its releases. All amounts below are NOK after pricing surpluses and shortfalls.

| Contract in MWh | Dry (25%) | Normal (50%) | Wet (25%) | Expected NOK |
|---|---:|---:|---:|---:|
| Mean inflow · 0.5 then 2 | -5.00 | 175.00 | 270.00 | 153.75 |
| Stochastic · 0 then 1 | 100.00 | 180.00 | 240.00 | 175.00 |
| Perfect information · varies | 100.00 | 200.00 | 300.00 | 200.00 |

Planning for the three scenarios improves expected settlement by **21.25 NOK**. Knowing the scenario before making a promise would add another **25.00 NOK**.

The deterministic mean-inflow calculation gives 225.00 NOK if the average inflow arrives exactly. Repricing its actual contract under the three possible inflows gives 153.75 NOK in expectation. The dry branch alone incurs 230 NOK in buybacks against 225 NOK of contracted sales.

The second MWh promised in hour two is worth 20 NOK extra if water is plentiful and costs 80 NOK if it is dry. At 20% dry probability every second-hour commitment from 1 through 2 MWh is equally good with zero promised in hour one. Try 19%, 20% and 21% in the exercise.

The wet branch generates 4 MWh and routes 1 MWh-equivalent through a controlled bypass. Every scenario finishes with 1 MWh in storage. Prices, probabilities, flows and settlement terms are invented. This is a teaching case, with no inference about live bids or profitability.

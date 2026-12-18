# Forecast error and the value of water

Four synthetic hours. Hindsight uses the realized prices and sets an upper bound.

| Policy | Gross NOK | vs flat (NOK) | Below hindsight (NOK) | Energy (MWh) | End (MWh) | Spill (m³) |
|---|---:|---:|---:|---:|---:|---:|
| Flat | 85.00 | +0.00 | 55.00 | 2.00 | 1.00 | 0.00 |
| Forecast | 90.00 | +5.00 | 50.00 | 2.00 | 1.00 | 0.00 |
| Hindsight | 140.00 | +55.00 | 0.00 | 2.00 | 1.00 | 0.00 |

The forecast's share of the available improvement is **9.1%**.

All schedules passed independent physical replay. Revenue excludes costs and terminal water value.

![Forecast and actual prices, generation and storage](comparison.png)

[Inspect the interval ledger](dispatch.csv)

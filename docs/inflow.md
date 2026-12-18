# How much power would you promise before you know the inflow?

[Try the exercise](../results/inflow/index.html) · [Results](../results/inflow/summary.md) · [Hourly ledger](../results/inflow/ledger.csv) · [All 101 settings](../results/inflow/probability.csv)

At 25% probability of dry weather the best common contract promises just 1 MWh, even though the average inflow supplies 2.5 MWh. Why? An additional MWh sold in hour two earns 20 NOK more than a surplus sale if water is plentiful. In a dry hour its buyback costs 80 NOK more than the sale earns. At these odds the expected change is 0.75 × 20 − 0.25 × 80 = **−5 NOK**.

All numbers are invented. This exercise isolates supply uncertainty. Historical NO5 and NO3 results use other assumptions. No part of this settlement rule is calibrated to a Norwegian market.

## What is known when?

1. **Commit.** Prices and the distribution of inflow are known. Promise one quantity per hour. Every scenario shares the same vector of promises. This is non-anticipativity.
2. **Dispatch.** The entire two-hour path becomes known before the first release. Generate within the physical limits and pay for missing MWh or sell excess MWh. These adaptive decisions are called recourse.

The second step has more information than an operator would usually have. There is no sequential inflow forecast, auction acceptance uncertainty, operating cost, ramp constraint or price impact. The objective maximizes expected settlement. A more risk-averse producer could make a different choice.

| Input | Hour 1 | Hour 2 |
|---|---:|---:|
| Contract price, NOK/MWh | 50 | 100 |
| Sell excess, NOK/MWh | 30 | 80 |
| Buy shortfall, NOK/MWh | 100 | 180 |
| Dry inflow, 25%, MWh equivalent | 0 | 1 |
| Normal inflow, 50%, MWh equivalent | 1 | 1 |
| Wet inflow, 25%, MWh equivalent | 1 | 4 |

A constant yield of 1 MWh per 3,600 m³ converts the water to electrical energy. The reservoir holds 2 MWh and starts and ends with 1 MWh in **every** scenario. The turbine can pass 2 m³/s and generate at most 2 MW. A controlled bypass can pass 1 m³/s without generating. The model allows no uncontrolled overflow. Water accounting holds at each interval boundary. The January 2000 timestamps simply define two equal intervals.

## Check one commitment by hand

The mean inflow is (0.75, 1.75) MWh. With known average water the operator would produce (0.5, 2) and receive 225 NOK. Freeze that promise and evaluate it in the original scenarios.

| Path | Generation, MWh | Settlement arithmetic, NOK | Net NOK |
|---|---|---|---:|
| Dry | 0, 1 | 225 − 0.5 × 100 − 1 × 180 | −5 |
| Normal | 0, 2 | 225 − 0.5 × 100 | 175 |
| Wet | 2, 2 | 225 + 1.5 × 30 | 270 |

The weighted result is **153.75 NOK**. The stochastic commitment (0, 1) earns 100, 180 and 240 NOK respectively, averaging **175 NOK**. A producer told the path before committing can promise exactly the generation shown above and average **200 NOK**.

* The **value of the stochastic solution** is 175 − 153.75 = **21.25 NOK**. Compare both promises under the same distribution.
* The **expected value of perfect information** is 200 − 175 = **25 NOK**. This bounds how much eliminating inflow uncertainty could be worth under these assumptions.

The wet path enters hour two empty. Incoming water of 4 MWh then leaves 1 MWh stored after generating 2 MWh and bypassing 1 MWh equivalent. Turning off the bypass makes this branch infeasible.

## The linear program

The [solver](../hydropower/inflow.py) uses MWh throughout the optimization. For interval length Δ in seconds and yield k in MWh/m³, let G = min(maximum flow × Δ × k, rated MW × Δ / 3,600). Let B be the bypass capacity in MWh equivalent and C the reservoir capacity. Both the contract q and generation g are bounded by G. For each scenario s and time t, let I be inflow, S closing inventory, b bypass, u shortfall and x surplus.

```text
maximize   Σ_t p_t q_t + Σ_s π_s Σ_t (sell_t x_st − buy_t u_st)

subject to S_st = S_s,t−1 + I_st − g_st − b_st
           g_st + u_st − x_st = q_t
           0 ≤ S_st ≤ C,  0 ≤ b_st ≤ B_t,  0 ≤ g_st, q_t ≤ G_t
           u_st, x_st ≥ 0,  S_s0 = initial,  S_sT = terminal
```

There is only one block of q variables. A branch cannot quietly change its contract. The strict spread sell < p < buy means reducing simultaneous shortfall and surplus by the same quantity always improves the objective. The physical schedule's gross valuation at p is used for replay only. The financial account includes contracted sales and deviations exactly once.

The solver first uses the mean inflow and then fixes that solution's q in the full model. It also solves the full model with a free common q. Only the perfect-information benchmark solves each branch with its own q. All solves must pass [independent verification](../hydropower/inflow_verify.py).

## A continuous solution without a solver

Write the promises as (a, h) and the dry probability as d. The other probabilities are 2(1 − d)/3 and (1 − d)/3. When there are R = 1 or 2 MWh, every split of the water between the two hours is feasible. Allocate water to avoid hour-two buybacks at 180, then hour-one buybacks at 100, then sell surplus in hour two at 80. Any remaining surplus fits there. In the wet case the turbine runs at its 2 MW limit in both hours because even surplus has positive value.

```text
Dry or normal    80R − 50a − 80h + 80 min(R,h) + 20 min(R,a+h)
Wet              220 + 20(a+h)
```

In a dry or normal path each extra unit of a loses at least 30 NOK. Wet gains 20, with probability at most one third. Hence the optimum has a = 0. The slope in h is +20 up to 1 MWh, then 20 − 100d. The continuous optimum is therefore max(200 − 100d, 220 − 200d) NOK. No grid search is needed.

| Dry probability | Optimal hour 2 sale | Expected NOK |
|---|---:|---:|
| 19% | 2 MWh | 182 |
| 20% | Any value from 1 to 2 MWh | 180 |
| 21% | 1 MWh | 179 |

At the tie the exercise displays 2 MWh after verifying it against the unrestricted solution. The [rational arithmetic test](../tests/test_inflow_oracle.py) checks the entire probability slider against the formula. Manual changes use the same marginal ordering in the browser. The reference plans come from Python.

## Why trust a claimed optimum?

Feasibility alone cannot show that no better policy exists. The verifier uses the solver's marginal values as candidate prices and derives an upper bound directly from the physics. This check uses no solver matrices.

Let z be any delivery value between sell and buy. Deviation cash is at most z(g − q) for either sign of g − q. Add the water equation's zero residual multiplied by any finite water value y. The remaining terms are linear in bounded variables. Each positive coefficient earns at most its coefficient times its upper limit. A negative coefficient earns at most zero for a variable with lower bound zero.

For each scenario, use [v]₊ = max(v,0) and add the following over time.

```text
y_t (I_t + initial if first, otherwise I_t)
+ G_t [z_t − y_t]₊ + B_t [−y_t]₊
+ C [y_(t+1) − y_t]₊        before the final interval
  or −y_T terminal           at the final interval
```

Take the probability-weighted sum of those terms. The missing contract term depends on the information set. For each interval write r_s = p − z_s.

* Fixed contract adds q Σ_s π_s r_s.
* A free common contract adds G [Σ_s π_s r_s]₊.
* Perfect information adds G Σ_s π_s [r_s]₊.

The feasible cash and bound must agree within numerical tolerances (absolute 10⁻⁷ NOK or relative 10⁻¹⁰). Each branch must also close its own bound at the proposed contract before probability weighting. For perfect information the branch contract is free. This catches bad dispatch even when the probability is tiny. If numerical scaling prevents certification the experiment raises an error.

[Corruption tests](../tests/test_inflow_certificate.py) cover a rare path with a hidden 180 NOK loss and a sub-tolerance energy error with a detectable cash impact. [Ledger tests](../tests/test_inflow_ledger.py) independently reconstruct the published figures.

## Reproduce

From the project root after installing the locked environment, run

```sh
uv run --locked --offline python -m unittest discover -p "test_inflow*.py" -v
uv run --locked --offline python -m hydropower inflow --output build/inflow
```

Open `build/inflow/index.html` directly in a browser. The page contains all inputs. It needs no Python installation, web service or network connection once built.

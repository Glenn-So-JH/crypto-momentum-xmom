# Strategy report: a costed, market-neutral crypto momentum book (Handoff #9)

**Verdict: USABLE FOR PAPER TRADING** under the decision rule pre-registered in `strategy_research.py`. Frozen config: **D55|2w|band0.5%|in$25M** (`research/frozen_strategy.json`). Research and paper only: no keys, no orders, nothing deployed.

> Iteration 1 (pre-registered, research/iter1/): plain $10M liquidity floor, 8 configs; selected D55|2w|band0.5%; net Sharpe +0.64, 57% folds positive, forward holdout -7.9% (Sharpe -0.88): NOT USABLE. Diagnosis: impact was 63% of cost, concentrated in $10-50M ADV coins; 39% of turnover was forced exits from coins flickering across the threshold. Iteration 2 changes only the universe rule (hysteresis) and cadence, pre-registered in `strategy_research.py` before it ran.

## 1. What the strategy is

- **Signals:** donchian_55. `donchian_55` = where each coin's close sits in its trailing 55-day range (-1 at the low, +1 at the high); `mom_accel_30` = 14-day change in 30-day momentum.
- **Construction (per sleeve, each rebalance):** cross-sectional z-score over the tradable universe (winsorized at 3), weights proportional to z / 30d vol, a BTC perp hedge leg that sets ex-ante beta to zero (rolling 90d betas), scaled to 15% forecast vol under a 200% gross cap and 10% per-name cap. Sleeves blended at equal capital.
- **Trading:** rebalance every 2 Monday close(s); no-trade band 0.5% of NAV per name (hedge always re-solved); forced exit when a coin leaves the universe.
- **Instruments and universe:** Binance USDT-margined crypto perpetuals (equity, commodity, FX and index perps excluded). A coin ENTERS the universe when its trailing-30d median dollar volume reaches $25M and LEAVES only below $12M (hysteresis, point in time, delisted contracts included).
- **Costs charged:** 5 bps taker fee + liquidity-tiered half-spread (0.5 to 6 bps) + square-root impact 0.5 x daily vol x sqrt(trade / ADV) at a $10M book, and the actual 8-hourly funding each position paid or received.

## 2. The pre-registered grid (playground, net)

Playground 2020-05-04 to 2024-12-31. Eight configs, fixed before any net result. Selection: best net Sharpe, ties within 0.10 to the lower-turnover config.

| config | gross Sharpe | net Sharpe | net CAGR | maxDD | turnover/yr | costs/yr | funding/yr |
|---|---:|---:|---:|---:|---:|---:|---:|
| D55|2w|band0.5%|in$25M **(selected)** | +1.20 | +0.91 | +19.5% | -38.9% | 1712% | 9.4% | -3.1% |
| D55|2w|band0.5%|in$50M | +0.99 | +0.79 | +14.4% | -27.3% | 1450% | 6.5% | -2.8% |
| D55|4w|band0.5%|in$25M | +0.65 | +0.49 | +8.9% | -45.6% | 1182% | 6.3% | -2.6% |
| D55|2w|band0.5%|in$100M | +0.48 | +0.35 | +4.9% | -30.7% | 1205% | 4.3% | -2.1% |
| D55|4w|band0.5%|in$50M | +0.38 | +0.27 | +3.5% | -52.8% | 1019% | 4.6% | -2.3% |
| D55|4w|band0.5%|in$100M | -0.06 | -0.13 | -4.6% | -53.0% | 833% | 3.0% | -1.7% |

Plateau check: the 3 one-step neighbours of the pick have net Sharpe +0.49, +0.79, +0.35: all positive, the pick sits on a plateau. 1 config(s) fell inside the 0.10 tie band.

Disclosure: the `donchian_55`-alone sleeve was added to the grid because Handoff #8 showed it beating the blend gross on overlapping data. That is earlier-results-informed choice; it is counted in K and is one more reason the forward holdout below matters more than the playground.

## 3. The frozen config: where the money goes

Playground: gross Sharpe +1.20 -> **net Sharpe +0.91**, net CAGR +19.5%, vol 22.4%, maxDD -38.9%, Calmar +0.50, realized beta to BTC +0.027.

| year | gross P&L | trading costs | funding | net P&L | net Sharpe |
|---|---:|---:|---:|---:|---:|
| 2020 | +35.3% | -4.1% | +2.8% | +34.1% | +2.67 |
| 2021 | +44.2% | -8.2% | +1.4% | +37.4% | +1.49 |
| 2022 | -19.7% | -11.0% | -0.1% | -30.7% | -1.36 |
| 2023 | +30.1% | -9.3% | +7.1% | +27.9% | +1.61 |
| 2024 | +33.7% | -11.1% | +3.5% | +26.0% | +1.02 |
| 2025 | +39.8% | -11.7% | +5.9% | +34.1% | +1.48 |
| 2026 | -8.5% | -8.5% | +4.8% | -12.1% | -0.73 |

(Yearly P&L columns are simple sums of daily returns, so they add across; Sharpe is annualized with 365.)

![equity](figures/h9_equity.png)

### Regime breakdown: frozen config, net, playground

**By trend regime (BTC vs 200d SMA):**

| regime | days | total ret | CAGR | vol | Sharpe | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| bull | 1012 | +109.2% | +18.0% | 23.6% | +1.25 | -20.9% |
| bear | 616 | -6.7% | -2.0% | 21.2% | -0.09 | -35.8% |

**By named eras:**

| regime | days | total ret | CAGR | vol | Sharpe | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| 2020-21 bull | 556 | +83.5% | +49.1% | 23.2% | +1.83 | -15.5% |
| 2022 bear | 416 | -23.6% | -21.1% | 22.3% | -0.95 | -35.8% |
| 2023-24 recovery | 731 | +63.6% | +27.9% | 21.7% | +1.24 | -20.9% |

## 4. Robustness: costs, funding, capacity, folds

| trading-cost multiplier | 0x | 0.5x | 1x (base) | 2x | 3x |
|---|---:|---:|---:|---:|---:|
| net Sharpe (playground) | +1.34 | +1.11 | +0.91 | +0.54 | +0.21 |

Funding switched off entirely: net Sharpe +0.78 (vs +0.91 with funding), so funding is worth -0.13 Sharpe to this book.

| book size | $1M | $10M | $50M | $100M | $250M | $500M |
|---|---:|---:|---:|---:|---:|---:|
| net Sharpe | +1.11 | +0.91 | +0.58 | +0.37 | +0.03 | -0.29 |

![costs and capacity](figures/h9_costs_capacity.png)

Walk-forward consistency (anchored, 13-week folds, frozen params): positive in 9/14 folds (64%). Fold returns: +4.0%, +8.2%, +2.3%, -10.5%, -18.7%, -5.3%, +4.4%, -3.4%, +11.4%, +10.9%, +14.0%, -5.3%, +2.6%, +9.4%.

Deflated Sharpe: DSR = 0.390 with K = 96 (every backtest in the project ledger). Verdict: indistinguishable from selection noise.

## 5. Out-of-sample

- **Vault era 2025-01-01 to 2026-07-02 (previously viewed once in Handoff #8, so NOT clean):** net Sharpe +0.83, total +25.9%, maxDD -18.3%.
- **Forward window 2026-07-03 to 2026-12-08 (SECOND look: this window was viewed once in iteration 1, so it is no longer clean):** net Sharpe -0.58, total -5.1%, maxDD -10.2%, realized beta +0.075, over 159 days. BTC over the same window: total -23.1%, maxDD -50.3%.
  At ~22 weekly observations the Sharpe standard error is about 1.5: this checks for disaster and breakage, it cannot certify an edge.

## 6. Decision rule (pre-registered)

- PASS: (a) playground net Sharpe >= 0.75
- PASS: (b) >= 60% of walk-forward folds positive
- PASS: (c) net Sharpe > 0 at 2x trading costs
- PASS: (d) forward holdout: return > -10% and maxDD > -15%

**USABLE FOR PAPER TRADING.**

## 7. Paper-trading protocol and kill rule (written before the first paper book)

No clean historical holdout remains, so the real out-of-sample test is forward paper trading. Protocol, fixed now:

1. Every rebalance Monday (cadence: every 2 weeks) run `make perp && make book` after the 00:00 UTC close and record the target book.
2. Track the paper book with the same cost and funding model as this backtest; log every book and the realized P&L in `research/paper_log.csv`.
3. **Kill (stop paper trading, return to research) if any of:** paper drawdown worse than -15%; 26-week paper Sharpe below -1.0; realized beta to BTC outside +/-0.25 over any 13 weeks; or a cost-per-turnover more than 1.5x the model.
4. **Graduate (eligible for a capital decision, owner's call) only after** 52 weeks of paper trading with net Sharpe >= 0.5 and no kill trigger. With ~52 weekly observations the Sharpe standard error is ~1.0, so even graduation is evidence, not proof.

## 8. How to use it

```bash
make perp            # refresh perp prices + funding, rebuild panels
make book            # today's target book -> research/target_book_<date>.csv
make strategy        # re-run this research (appends to the trials ledger)
```

The target book is a list of perp weights (fraction of NAV, signed) and dollar notionals for a chosen book size, plus its ex-ante beta and gross. It is a paper signal: placing orders, sizing real capital, and venue/margin choices are outside this project's hard stop.

## 9. Limitations

- **Statistics:** one market cycle of perp history; the DSR above is the honest multiple-testing view, and the forward window is short and, for iteration 2, no longer clean.
- **Two iterations:** iteration 2 was designed after seeing iteration 1 fail. Its changes are mechanism-level (liquidity buffer, cadence), but the act of iterating is itself a degree of freedom the ledger counts in K.
- **Cost model is a model:** fee and funding are real; spread tiers and the impact coefficient are standard assumptions, not measured fills. The cost multiplier table shows how much error the result tolerates.
- **Execution at the daily close** is assumed; real fills slip around it.
- **Single-factor neutrality** (BTC): residual sector/size tilts may remain.
- **Exchange risk:** a single venue (Binance) for data and, notionally, execution.

# Strategy report: a costed, market-neutral crypto momentum book (Handoff #9)

**Verdict: NOT USABLE** under the decision rule pre-registered in `strategy_research.py`. Frozen config: **D55|2w|band0.5%** (`research/frozen_strategy.json`). Research and paper only: no keys, no orders, nothing deployed.

## 1. What the strategy is

- **Signals:** donchian_55. `donchian_55` = where each coin's close sits in its trailing 55-day range (-1 at the low, +1 at the high); `mom_accel_30` = 14-day change in 30-day momentum.
- **Construction (per sleeve, each rebalance):** cross-sectional z-score over the tradable universe (winsorized at 3), weights proportional to z / 30d vol, a BTC perp hedge leg that sets ex-ante beta to zero (rolling 90d betas), scaled to 15% forecast vol under a 200% gross cap and 10% per-name cap. Sleeves blended at equal capital.
- **Trading:** rebalance every 2 Monday close(s); no-trade band 0.5% of NAV per name (hedge always re-solved); forced exit when a coin leaves the universe.
- **Instruments and universe:** Binance USDT-margined perpetuals; a coin is tradable on a date only if its perp was listed and its trailing-30d median dollar volume was >= $10M (point in time, delisted contracts included).
- **Costs charged:** 5 bps taker fee + liquidity-tiered half-spread (0.5 to 6 bps) + square-root impact 0.5 x daily vol x sqrt(trade / ADV) at a $10M book, and the actual 8-hourly funding each position paid or received.

## 2. The pre-registered grid (playground, net)

Playground 2020-05-04 to 2024-12-31. Eight configs, fixed before any net result. Selection: best net Sharpe, ties within 0.10 to the lower-turnover config.

| config | gross Sharpe | net Sharpe | net CAGR | maxDD | turnover/yr | costs/yr | funding/yr |
|---|---:|---:|---:|---:|---:|---:|---:|
| D55|2w|band0.5% **(selected)** | +0.96 | +0.64 | +13.1% | -44.0% | 1921% | 11.1% | -3.9% |
| D55|2w|band0.0% | +0.93 | +0.60 | +12.2% | -43.0% | 2046% | 11.5% | -3.9% |
| D55|1w|band0.5% | +1.09 | +0.57 | +11.2% | -50.2% | 2787% | 15.8% | -4.0% |
| D55|1w|band0.0% | +1.09 | +0.54 | +10.5% | -53.7% | 3054% | 16.7% | -4.0% |
| D55+ACC|1w|band0.5% | +0.61 | +0.17 | +1.5% | -45.7% | 2389% | 11.5% | -3.6% |
| D55+ACC|2w|band0.0% | +0.43 | +0.16 | +1.2% | -41.8% | 1818% | 8.5% | -3.5% |
| D55+ACC|1w|band0.0% | +0.59 | +0.13 | +0.7% | -46.0% | 2676% | 12.1% | -3.6% |
| D55+ACC|2w|band0.5% | +0.39 | +0.13 | +0.7% | -43.9% | 1693% | 8.1% | -3.5% |

Plateau check: the 3 one-step neighbours of the pick have net Sharpe +0.57, +0.60, +0.13: all positive, the pick sits on a plateau. 3 config(s) fell inside the 0.10 tie band.

Disclosure: the `donchian_55`-alone sleeve was added to the grid because Handoff #8 showed it beating the blend gross on overlapping data. That is earlier-results-informed choice; it is counted in K and is one more reason the forward holdout below matters more than the playground.

## 3. The frozen config: where the money goes

Playground: gross Sharpe +0.96 -> **net Sharpe +0.64**, net CAGR +13.1%, vol 23.4%, maxDD -44.0%, Calmar +0.30, realized beta to BTC +0.026.

| year | gross P&L | trading costs | funding | net P&L | net Sharpe |
|---|---:|---:|---:|---:|---:|
| 2020 | +46.9% | -5.7% | +3.8% | +45.0% | +3.32 |
| 2021 | +32.9% | -9.2% | +0.6% | +24.3% | +0.95 |
| 2022 | -27.8% | -12.1% | +0.1% | -39.8% | -1.72 |
| 2023 | +30.4% | -11.5% | +9.9% | +28.8% | +1.48 |
| 2024 | +21.5% | -13.3% | +3.8% | +12.0% | +0.45 |
| 2025 | +35.7% | -13.3% | +4.3% | +26.7% | +1.11 |
| 2026 | -6.2% | -10.5% | +8.9% | -7.7% | -0.42 |

(Yearly P&L columns are simple sums of daily returns, so they add across; Sharpe is annualized with 365.)

![equity](../figures/h9_iter1_equity.png)

### Regime breakdown: frozen config, net, playground

**By trend regime (BTC vs 200d SMA):**

| regime | days | total ret | CAGR | vol | Sharpe | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| bull | 1012 | +79.6% | +14.0% | 25.0% | +0.97 | -19.1% |
| bear | 616 | -15.3% | -4.8% | 21.7% | -0.35 | -40.4% |

**By named eras:**

| regime | days | total ret | CAGR | vol | Sharpe | maxDD |
|---|---:|---:|---:|---:|---:|---:|
| 2020-21 bull | 556 | +79.0% | +46.6% | 24.1% | +1.71 | -16.2% |
| 2022 bear | 416 | -30.3% | -27.2% | 22.7% | -1.28 | -40.4% |
| 2023-24 recovery | 731 | +42.3% | +19.3% | 23.3% | +0.87 | -19.1% |

## 4. Robustness: costs, funding, capacity, folds

| trading-cost multiplier | 0x | 0.5x | 1x (base) | 2x | 3x |
|---|---:|---:|---:|---:|---:|
| net Sharpe (playground) | +1.13 | +0.87 | +0.64 | +0.24 | -0.11 |

Funding switched off entirely: net Sharpe +0.49 (vs +0.64 with funding), so funding is worth -0.15 Sharpe to this book.

| book size | $1M | $10M | $50M | $100M | $250M | $500M |
|---|---:|---:|---:|---:|---:|---:|
| net Sharpe | +0.88 | +0.64 | +0.29 | +0.06 | -0.30 | -0.61 |

![costs and capacity](../figures/h9_iter1_costs_capacity.png)

Walk-forward consistency (anchored, 13-week folds, frozen params): positive in 8/14 folds (57%). Fold returns: +5.1%, +6.0%, +2.3%, -12.6%, -19.6%, -4.8%, +0.3%, -6.3%, +14.8%, +13.7%, +10.6%, -7.2%, -0.9%, +2.8%.

Deflated Sharpe: DSR = 0.238 with K = 89 (every backtest in the project ledger). Verdict: indistinguishable from selection noise.

## 5. Out-of-sample

- **Vault era 2025-01-01 to 2026-07-02 (previously viewed once in Handoff #8, so NOT clean):** net Sharpe +0.78, total +25.2%, maxDD -20.3%.
- **Forward holdout 2026-07-03 to 2026-12-08 (never viewed; one look, frozen config only):** net Sharpe -0.88, total -7.9%, maxDD -14.7%, realized beta +0.110, over 159 days. BTC over the same window: total -23.1%, maxDD -50.3%.
  At ~22 weekly observations the Sharpe standard error is about 1.5: this checks for disaster and breakage, it cannot certify an edge.

## 6. Decision rule (pre-registered)

- FAIL: (a) playground net Sharpe >= 0.75
- FAIL: (b) >= 60% of walk-forward folds positive
- PASS: (c) net Sharpe > 0 at 2x trading costs
- PASS: (d) forward holdout: return > -10% and maxDD > -15%

**NOT USABLE.**

## 7. How to use it

```bash
make perp            # refresh perp prices + funding, rebuild panels
make book            # today's target book -> research/target_book_<date>.csv
make strategy        # re-run this research (appends to the trials ledger)
```

The target book is a list of perp weights (fraction of NAV, signed) and dollar notionals for a chosen book size, plus its ex-ante beta and gross. It is a paper signal: placing orders, sizing real capital, and venue/margin choices are outside this project's hard stop.

## 8. Limitations

- **Statistics:** one market cycle of perp history; the DSR above is the honest multiple-testing view, and the forward holdout is short.
- **Cost model is a model:** fee and funding are real; spread tiers and the impact coefficient are standard assumptions, not measured fills. The cost multiplier table shows how much error the result tolerates.
- **Execution at the daily close** is assumed; real fills slip around it.
- **Single-factor neutrality** (BTC): residual sector/size tilts may remain.
- **Exchange risk:** a single venue (Binance) for data and, notionally, execution.

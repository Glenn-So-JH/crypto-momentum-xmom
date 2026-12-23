# Market-neutral crypto strategy on perpetual futures

A systematic long-short book of about 110 Binance perpetuals, dollar- and beta-neutral, traded a
little every day. Built from raw public data to a costed backtest, with the design committed to
git before the results existed.

**Test period, January 2025 to December 2026, net of fees, spread, impact and funding:**

| | Development 2020-24 | Test 2025-26 | Bitcoin 2025-26 |
|---|---:|---:|---:|
| Sharpe ratio | 1.54 | **1.07** (90% interval −0.14 to 2.26) | −0.58 |
| Return | 21.3% a year | 14.1% a year | −52% in total |
| Volatility (target 15%) | 13.8% | 13.1% | |
| Worst drawdown | −11.4% | −12.8% | −65% |

![Growth of $1, net of all costs, against Bitcoin at the same volatility](report/equity.png)

**[Four-page report (PDF)](report/report.pdf)**

## How it works

1. **Signals.** Trend, carry (funding), order flow and low volatility, at equal weight.
   [`xmom/book.py`](xmom/book.py)
2. **Portfolio.** Project out dollar and Bitcoin exposure, scale to 15% volatility by replaying
   recent returns through today's weights, cap each target at 5% of capital and 1% of daily volume.
3. **Execution.** Close 2/15 of the gap to target each day, one full day after the signal.
   [`xmom/simulate.py`](xmom/simulate.py)
4. **Costs.** Spreads and adverse selection measured from 50 million trades; square-root impact;
   the funding each position actually paid or received. [`microstructure.py`](microstructure.py),
   [`xmom/costs.py`](xmom/costs.py)

## Why you might believe it

![Placebo runs and passive-fill markouts](report/checks.png)

- **Design first.** Signals, directions, weights and the test split were
  [committed](research/PREREGISTRATION_V2.md) before any of the new signals was run.
- **Placebo.** 120 runs with signals shuffled between coins average a Sharpe of −0.27. None beat
  the strategy over the full period.
- **Every backtest is counted.** All 147 are in the [trials ledger](research/TRIALS_LEDGER.csv).
- **No look-ahead.** Tests corrupt future data and check that past positions do not move.

## Why you might not

- The test interval includes zero, and the deflated Sharpe ratio over all 147 trials is 0.43.
- Carry and low volatility lost money in the test period.
- An earlier trend signal had already been scored on 2025-26. Without trend, the test Sharpe is 0.54.
- 39% of the test return comes from a small short tilt to altcoins against Bitcoin.
- Without funding income the test Sharpe is 0.43.
- Paper only. Impact has not been checked against real orders.

The [report](report/report.pdf) covers sensitivities and capacity. [`archive/`](archive/README.md)
has the earlier versions, including the one that failed its own pass mark.

## Reproduce it

Public data, no account or API keys. The report's PDF step needs Google Chrome.

```bash
make setup data                  # ~15 minutes, mostly downloading
make strategy placebo report     # ~2 minutes
make test
```

`make forward` saves the day's target book and scores every book saved so far. Committing the
files in [`forward/`](forward) gives them timestamps that cannot be back-dated.

Research only. Nothing here places orders, and none of it is investment advice.

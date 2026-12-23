# Strategy v2: design fixed before any v2 result

Written and committed before running any backtest of the carry, flow or low-volatility
signals, or of the combined book. The commit timestamp is the evidence.

## Why a v2

An adversarial audit of the frozen v1 strategy (single Donchian signal, rebalanced every
second Monday) found that the signal is robust but the engineering is not:

| test on v1 | result |
|---|---|
| All 14 possible start days of the same two-week cadence | net Sharpe 0.53 to 1.07 (2020-24), 0.44 to 1.16 (2025-26): every one positive, but half a Sharpe of pure schedule luck |
| Execution delayed one full day | 0.91 to 0.74 |
| Realised volatility against a 15% target | 17% to 25% every year: the single-factor risk model misses how alts move together |
| Trading costs | spreads assumed, not measured |
| Signals | one family |

## What changes, and why each change is not a parameter search

1. **Four signals from different families, signs fixed by prior evidence.** Trend (time in
   price channel, average of 28/55/110 days so no single window matters), carry (short high
   funding), order flow (taker-buy share, 14 days) and low volatility. Equal weight. No
   fitted weights.
2. **Partial adjustment instead of a rebalance calendar.** Trade 2/15 of the gap to target
   every day (Garleanu and Pedersen 2013). 2/15 gives the same average signal age as v1's
   two-week cadence, so it is a translation of v1, not a new choice.
3. **One-day execution delay in the headline result**, not as a sensitivity.
4. **Neutral to both the dollar and BTC beta by projection**, so the book needs no large BTC
   hedge leg.
5. **Risk forecast by replaying 90 days of returns through the current weights.** Same 15%
   target.
6. **Position limits:** 5% of NAV and 1% of the coin's daily dollar volume.
7. **Measured spreads** (122 coin-days, 50 million trades), 75th percentile of the fit, and a
   higher impact coefficient than v1 (2/3 rather than 1/2).

Universe unchanged from v1 (enter at $25M trailing-median daily volume, leave below $12.5M).

## Data split

- **Development: 2020-06-01 to 2024-12-31.** The only data used for any decision.
- **Test: 2025-01-01 to 2026-12-21.** For carry, flow, low volatility and the combined book
  this is untouched. For the trend signal it is NOT: v1 was scored on it. Any test-period
  result has to be read with that in mind, and the three new signals are also reported on
  the test period without trend.

## Rules

- A signal is kept if its standalone net Sharpe is above zero in development. All four are
  reported either way.
- Kept signals are combined at equal weight. The combined book is scored once on the test
  period.
- The result is published whatever it is. There will be no v3 tuned on the same test data.
- Everything varied afterwards (trading speed, delay, universe, book size, costs) is a
  sensitivity check, labelled as one, and is never used to change the headline.

# XMom: Crypto Cross-Sectional Momentum

A first-principles, fully documented personal quant project: build a systematic long-only crypto momentum strategy, validate it honestly, and run it live with real capital.

This is a learning project run to professional standards. The goal is not a "money printer," it is a reproducible, honest pipeline and a clear answer to the question: *does cross-sectional momentum in crypto survive realistic transaction costs?*

## Start here
1. `docs/00_PROJECT_CHARTER.md` - the scope, thesis, risk rules, and what success means.
2. `docs/01_ROADMAP.md` - the phase-by-phase learning and build plan.
3. `docs/RESOURCES.md` - curated books, papers, and tool docs.
4. `PROGRESS_LOG.md` - the running journal (and the seed for the LinkedIn series).

## Folder layout
```
crypto-momentum/
  docs/         charter, roadmap, decision log, specs, phase designs, research synthesis
  xmom/         the library: config, data, quality, universe, engine, metrics,
                strategies (S1-S6), phase2 (base case + challenger), validation (DSR, folds)
  data/raw/     downloaded OHLCV, Kraken + secondary venue + spliced (gitignored)
  data/processed/  cleaned panels, universe membership, provenance (gitignored)
  research/     committed results: reports, figures, trials ledger, data notes
  backtest/     (reserved) event-driven backtest code
  portfolio/    (reserved) position sizing, risk management
  live/         (reserved) the execution engine (paper, then live)
  logs/         run logs (gitignored)
  tests/        unit tests: engine gates, look-ahead guards, strategies, validation
  notebooks/    exploratory Jupyter notebooks
  phase0_hello.py          live bid/ask/spread/fee check (Phase 0)
  phase1_fetch_data.py     enumerate + fetch + deep-splice OHLCV -> data/raw (Stage A)
  phase1_build_universe.py clean + point-in-time liquidity screen (Stage A)
  phase1_run_ladder.py     the S1-S6 validation ladder -> research/PHASE1_RESULTS.md
  phase2_run.py            base case vs challenger -> research/PHASE2_RESULTS.md
  Makefile                 make data / make backtests / make test
  PROGRESS_LOG.md
  README.md
```

## Reproduce everything
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
make data        # rebuild the full dataset from public APIs (~20 min, no keys)
make test        # engine sanity, look-ahead guards, 50+ unit tests
make backtests   # Stage C ladder + Phase 2 head-to-head, reports into research/
```

## The frozen strategy (Handoff #9)
Market-neutral crypto momentum on Binance USDT-M perps: a 55-day Donchian channel
signal, cross-sectionally z-scored, inverse-vol sized, BTC-beta hedged, 15% vol target,
rebalanced every 2 weeks with a hysteresis liquidity universe. Costed with real fees,
spread, square-root impact and actual funding. Full write-up:
[research/STRATEGY_REPORT.md](research/STRATEGY_REPORT.md). Status: paper trading only.

```bash
make perp            # refresh perp prices + funding (public data, no keys)
make book            # today's target book (paper signal, not an order)
make book SAVE=1     # on a scheduled rebalance: file it as a paper book
make paper           # replay paper books through the cost model, check the kill rule
```

## Ground rules
- **Earn complexity.** A transparent baseline exists before anything advanced.
- **Backtests are guilty until proven innocent.** Model costs, validate out-of-sample, count how many variants are tested.
- **Secret hygiene.** API keys are trade-only (never withdrawal), live in environment variables, and are never committed. See `.gitignore`.
- **Log everything.** Every session gets a `PROGRESS_LOG.md` entry; every live decision and fill is logged.

## Status
Handoff #9 complete (2026-12-10): a frozen, costed, market-neutral strategy that passes its
pre-registered decision rule and is now in forward paper trading (first paper rebalance
2026-12-21). Not statistically distinguishable from selection noise yet (DSR 0.39); no
capital decision until a year of paper results. See the progress log and
research/STRATEGY_REPORT.md.

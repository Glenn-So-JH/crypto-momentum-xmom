# Archive: how the project got here

Everything before strategy v2, kept because the dead ends are part of the work.
Run any script from the repo root with `PYTHONPATH=. python archive/<script>.py`.

| stage | scripts | write-up | outcome |
|---|---|---|---|
| Classic strategies on Kraken spot | `phase1_*.py` | `research/PHASE1_RESULTS.md` | Engine validated; long-only momentum dies on costs |
| Long-only trend with a regime gate | `phase2_run.py` | `research/PHASE2_RESULTS.md` | Works in bull markets only |
| Broad survivorship-aware universe | `discovery_*.py` | `research/DISCOVERY_BASELINES.md` | Wider universe hurts top-3 momentum |
| Nine market-neutral momentum signals | `alpha_research.py` | `research/ALPHA_RESEARCH_REPORT.md` | Nine signals were about two independent bets |
| v1: net of costs, iteration 1 | `strategy_research.py` | `research/iter1/` | Failed its own pre-registered rule |
| v1: net of costs, iteration 2 | `strategy_research.py --iter 2` | `research/STRATEGY_REPORT.md` | Passed; superseded by v2 after an audit |

`docs/` holds the planning notes, decision log and day-by-day progress log.

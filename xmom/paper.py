"""
paper.py  -  forward paper trading for the frozen strategy (Handoff #9).

Paper books are saved by generate_book.py --save to research/paper_books/book_<date>.csv,
one per scheduled rebalance, as signed NAV weights per asset. paper_track.py replays
them through the SAME net simulator the backtest used (fees, spread, impact, funding,
drift, bands) on the latest panels, and checks the kill rule fixed in
research/STRATEGY_REPORT.md section 7 before the first paper book existed.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import config, metrics

BOOKS = config.REPO_ROOT / "research" / "paper_books"

KILL = {
    "max_drawdown": -0.15,     # stop if paper drawdown worse than -15%
    "sharpe_26w": -1.0,        # stop if trailing 26-week Sharpe below -1.0
    "beta_13w": 0.25,          # stop if |realized beta to BTC| over 13 weeks exceeds 0.25
    "cost_ratio": 1.5,         # stop if realized cost per turnover > 1.5x model (needs real fills)
}
GRADUATE = {"weeks": 52, "sharpe": 0.5}


def load_books(directory: Path = BOOKS) -> pd.DataFrame:
    """Rebalance dates x assets of signed target weights, from saved paper books."""
    rows = {}
    for path in sorted(directory.glob("book_*.csv")):
        book = pd.read_csv(path, comment="#")
        date = pd.Timestamp(path.stem.split("_", 1)[1])
        rows[date] = book.set_index("asset")["weight"]
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).T.fillna(0.0).sort_index()


def kill_check(net: pd.Series, market: pd.Series) -> dict:
    """Evaluate the automatable kill criteria on a daily net paper return series."""
    out = {}
    eq = (1 + net).cumprod()
    dd = float((eq / eq.cummax() - 1).min()) if len(net) else 0.0
    out["drawdown"] = (dd, dd < KILL["max_drawdown"])
    r26 = net.tail(26 * 7)
    s26 = metrics.sharpe(r26) if len(r26) >= 26 * 7 else np.nan
    out["sharpe_26w"] = (s26, bool(s26 < KILL["sharpe_26w"]) if not np.isnan(s26) else False)
    j = pd.concat([net, market.reindex(net.index)], axis=1).dropna().tail(13 * 7)
    beta = float(j.iloc[:, 0].cov(j.iloc[:, 1]) / j.iloc[:, 1].var()) if len(j) >= 13 * 7 else np.nan
    out["beta_13w"] = (beta, bool(abs(beta) > KILL["beta_13w"]) if not np.isnan(beta) else False)
    out["killed"] = any(v[1] for k, v in out.items() if k != "killed")
    weeks = len(net) / 7
    s_all = metrics.sharpe(net) if len(net) > 20 else np.nan
    out["graduated"] = bool(weeks >= GRADUATE["weeks"] and not out["killed"]
                            and s_all >= GRADUATE["sharpe"])
    return out

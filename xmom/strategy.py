"""
strategy.py  -  turn alpha signals into rebalance-day target books (Handoff #9).

A strategy config is a dict:
    {"sleeves": ["donchian_55", "mom_accel_30"],   # equal-capital blend of these alphas
     "stride": 1,                                   # rebalance every N Mondays
     "band": 0.005}                                 # no-trade band (simulator param)

Each sleeve's target row is built by xmom.neutral (winsorized XS z-score, inverse vol,
BTC beta hedge, 15% vol target, gross and name caps). The blend is the simple average
of sleeve rows, which nets offsetting trades before they are made.

FROZEN_STRATEGY at the bottom is the configuration selected by the pre-registered rule in
strategy_research.py; generate_book.py builds today's book from it.
"""

from __future__ import annotations

import pandas as pd

from . import alphas, config, engine, neutral


def rebalance_schedule(index: pd.DatetimeIndex, t0: pd.Timestamp, stride: int) -> pd.DatetimeIndex:
    mondays = engine.rebalance_days(index, start=t0)
    return mondays[::stride]


def sleeve_targets(close, universe, risk, sleeve: str, days: pd.DatetimeIndex) -> pd.DataFrame:
    signal = alphas.ALPHAS[sleeve]["fn"](close)
    u = universe.reindex(index=close.index, columns=close.columns).fillna(False)
    vol, betas, resid, mvol = risk["vol"], risk["betas"], risk["resid"], risk["market_vol"]
    rows = pd.DataFrame(0.0, index=days, columns=close.columns)
    for t in days:
        elig = u.loc[t] & close.loc[t].notna() & signal.loc[t].notna() \
            & vol.loc[t].notna() & betas.loc[t].notna()
        if not elig.any() or not (mvol.loc[t] > 0):
            continue
        z = neutral.cross_sectional_zscore(signal.loc[t], elig)
        rows.loc[t] = neutral.build_book_row(z, vol.loc[t], betas.loc[t], resid.loc[t],
                                             float(mvol.loc[t]))
    return rows


def build_targets(close, universe, risk, cfg: dict, t0: pd.Timestamp) -> pd.DataFrame:
    days = rebalance_schedule(close.index, t0, cfg["stride"])
    rows = [sleeve_targets(close, universe, risk, s, days) for s in cfg["sleeves"]]
    return sum(rows) / len(rows)


def label(cfg: dict) -> str:
    short = {"donchian_55": "D55", "mom_accel_30": "ACC", "sharpe_mom_30": "SHM"}
    sl = "+".join(short.get(s, s) for s in cfg["sleeves"])
    lab = f"{sl}|{cfg['stride']}w|band{cfg['band']*100:.1f}%"
    if cfg.get("entry_adv"):
        lab += f"|in${cfg['entry_adv']/1e6:.0f}M"
    return lab


def frozen_strategy() -> dict:
    """The config chosen by the pre-registered rule in strategy_research.py. Written to
    research/frozen_strategy.json by that script; never edit it by hand."""
    import json
    path = config.REPO_ROOT / "archive" / "research" / "frozen_strategy.json"
    if not path.exists():
        raise FileNotFoundError("No frozen strategy yet: run `make strategy` first.")
    return json.loads(path.read_text())

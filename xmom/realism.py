"""
realism.py  -  the net-of-everything simulator for market-neutral perp books (Handoff #9).

What the gross engine ignored, and this charges:

  1. Trading costs, per name, per trade:
         cost_i = |dw_i| * (fee + half_spread_i + impact_i)
     fee         = taker fee (5 bps; Binance USDT-M VIP0 taker is 5.0 bps, maker 2.0)
     half_spread = tiered on trailing 30d median perp dollar volume (ADV)
     impact      = IMPACT_COEF * sigma_i * sqrt(trade_usd_i / ADV_i)   (square-root law,
                   sigma_i = trailing 30d daily vol). Size-aware, so capacity is testable.
  2. Funding: the perp's actual funding prints. A position w_i held over day t pays
         w_i(t-1) * funding_i(t)     (longs pay positive funding, shorts receive it).
  3. Drift: between rebalances the book is NOT re-trued for free. Weights drift with
     prices; trades happen only on rebalance days or forced universe exits.
  4. No-trade band: on rebalance days a non-hedge name trades only if its gap to target
     exceeds `band` (absolute NAV fraction) or it enters/exits the book. The BTC hedge
     leg is then re-solved so the post-trade book is beta-neutral again.

Sacred lag preserved: a target decided at the close of t is traded at the close of t and
first earns the t -> t+1 return.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config

FEE = 0.0005                      # taker, per side
IMPACT_COEF = 0.5                 # square-root impact coefficient
SPREAD_TIERS = [                  # (ADV floor in USD, half-spread)
    (1_000_000_000, 0.00005),
    (100_000_000, 0.00015),
    (20_000_000, 0.00030),
    (0, 0.00060),
]


def half_spread(adv: np.ndarray) -> np.ndarray:
    out = np.full_like(adv, SPREAD_TIERS[-1][1], dtype="float64")
    for floor, hs in reversed(SPREAD_TIERS):
        out = np.where(adv >= floor, hs, out)
    return out


@dataclass
class SimResult:
    gross: pd.Series        # price P&L before costs and funding
    funding: pd.Series      # funding paid (positive = cost)
    costs: pd.Series        # trading costs (fee + spread + impact)
    net: pd.Series          # gross - funding - costs
    turnover: pd.Series     # one-sided, 0.5 * sum|dw|
    gross_exposure: pd.Series
    weights: pd.DataFrame   # end-of-day post-trade weights


def simulate(
    close: pd.DataFrame,
    targets: pd.DataFrame,
    universe: pd.DataFrame,
    adv: pd.DataFrame,
    vol: pd.DataFrame,
    betas: pd.DataFrame,
    funding: pd.DataFrame,
    hedge: str = config.MN_MARKET_ASSET,
    band: float = 0.0,
    aum: float = 10_000_000.0,
    cost_mult: float = 1.0,
    charge_funding: bool = True,
) -> SimResult:
    """
    Drift-aware long-short simulation. `targets` holds target weight rows on rebalance
    days only (index = rebalance dates). Everything else comes from trailing panels.
    `cost_mult` scales all trading costs (sensitivity); `aum` sizes trades for impact.
    """
    cols = list(close.columns)
    h = cols.index(hedge)
    start = targets.index[0]
    idx = close.index[close.index >= start]
    R = close.pct_change(fill_method=None).reindex(idx).to_numpy()
    U = universe.reindex(index=idx, columns=cols).fillna(False).to_numpy()
    ADV = adv.reindex(index=idx, columns=cols).to_numpy()
    VOL = vol.reindex(index=idx, columns=cols).to_numpy()
    BETA = betas.reindex(index=idx, columns=cols).to_numpy()
    F = funding.reindex(index=idx, columns=cols).fillna(0.0).to_numpy() if charge_funding \
        else np.zeros((len(idx), len(cols)))
    T = targets.reindex(columns=cols).fillna(0.0)
    reb = {d: T.loc[d].to_numpy() for d in T.index}

    n, m = len(idx), len(cols)
    w = np.zeros(m)
    nav = 1.0
    out = {k: np.zeros(n) for k in ("gross", "funding", "costs", "turn", "gexp")}
    W = np.zeros((n, m))

    for i, d in enumerate(idx):
        if i > 0:
            r = R[i]
            dead = np.isnan(r) & (w != 0)          # price series ended: exit at last print
            r = np.nan_to_num(r, nan=0.0)
            g = float(w @ r)
            fpay = float(w @ F[i])
            out["gross"][i], out["funding"][i] = g, fpay
            w = w * (1.0 + r) / (1.0 + g) if g > -1.0 else np.zeros(m)
            w[dead] = 0.0

        new = w.copy()
        if d in reb:
            tgt = reb[d]
            gap = tgt - w
            enter_exit = (np.abs(tgt) > 1e-12) != (np.abs(w) > 1e-12)
            trade = (np.abs(gap) > band) | enter_exit
            trade[h] = False
            new = np.where(trade, tgt, w)
            b = np.nan_to_num(BETA[i], nan=0.0)
            b[h] = 0.0
            new[h] = -float(new @ b)            # re-solve hedge: book beta back to ~0
        # forced exits: a name that left the universe (or has no price) is sold today
        out_of_u = (~U[i]) & (np.abs(new) > 1e-12)
        out_of_u[h] = False
        if out_of_u.any():
            new[out_of_u] = 0.0
            b = np.nan_to_num(BETA[i], nan=0.0)
            b[h] = 0.0
            new[h] = -float(new @ b)

        dw = np.abs(new - w)
        if i > 0 and dw.sum() > 0:
            adv_i = np.nan_to_num(ADV[i], nan=1e6)
            adv_i = np.maximum(adv_i, 1e6)
            sig = np.nan_to_num(VOL[i], nan=0.05)
            trade_usd = dw * aum * nav
            per_unit = FEE + half_spread(adv_i) + IMPACT_COEF * sig * np.sqrt(trade_usd / adv_i)
            out["costs"][i] = cost_mult * float(dw @ per_unit)
        out["turn"][i] = 0.5 * dw.sum() if i > 0 else 0.0   # inception buy-in excluded
        w = new
        W[i] = w
        out["gexp"][i] = np.abs(w).sum()
        net_i = out["gross"][i] - out["funding"][i] - out["costs"][i]
        nav *= (1.0 + net_i)

    s = lambda k: pd.Series(out[k], index=idx)
    net = s("gross") - s("funding") - s("costs")
    return SimResult(gross=s("gross"), funding=s("funding"), costs=s("costs"), net=net,
                     turnover=s("turn"), gross_exposure=s("gexp"),
                     weights=pd.DataFrame(W, index=idx, columns=cols))

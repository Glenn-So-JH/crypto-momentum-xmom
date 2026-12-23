"""
simulate.py  -  daily net simulator for the v2 book.

The book does not jump to its target. Each day it closes a fixed fraction KAPPA of the gap
between where it is and where it wants to be (the partial-adjustment rule that is optimal
under quadratic costs, Garleanu & Pedersen 2013). That spreads every trade over many days,
which lowers impact, and removes any dependence on which weekday the strategy happens to
rebalance.

Timing. A desired book computed from the close of day t is traded at the close of day
t + DELAY (default 1) and first earns the return after that: a full day between seeing a
price and trading on it.

P&L = price return - funding paid - trading costs. Positions drift with prices between
trades. A contract that stops printing is closed at its last price.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import costs

KAPPA = 2.0 / 15.0        # same average signal age as a book fully turned over in 14 days
DELAY = 1
MIN_TRADE = 0.5e-4        # ignore trades under half a basis point of NAV


@dataclass
class Result:
    price: pd.Series
    funding: pd.Series      # positive = paid
    cost: pd.Series
    net: pd.Series
    turnover: pd.Series     # one-sided
    weights: pd.DataFrame


def simulate(P: dict[str, pd.DataFrame], desired: pd.DataFrame, start, aum: float = 1e7,
             kappa: float = KAPPA, delay: int = DELAY, cost_mult: float = 1.0) -> Result:
    close = P["close"]
    i0 = close.index.get_loc(start)
    idx = close.index[i0:]
    R = close.pct_change(fill_method=None).to_numpy()[i0:]
    live = close.notna().to_numpy()[i0:]
    F = P["funding"].fillna(0.0).to_numpy()[i0:]
    ADV, VOL = P["adv"].to_numpy()[i0:], P["vol"].to_numpy()[i0:]
    A = desired.shift(delay).fillna(0.0).to_numpy()[i0:]

    n, m = A.shape
    w, nav = np.zeros(m), 1.0
    price, fund, cost, turn = (np.zeros(n) for _ in range(4))
    W = np.zeros((n, m))
    for i in range(n):
        r = np.nan_to_num(R[i])
        price[i], fund[i] = w @ r, w @ F[i]
        w = w * (1 + r) / (1 + price[i] - fund[i])
        w[~live[i]] = 0.0
        dw = kappa * (A[i] - w)
        closing = (A[i] == 0) & (np.abs(w) < 5e-4)
        dw[closing] = -w[closing]
        dw[(np.abs(dw) < MIN_TRADE) & ~closing] = 0.0
        dw[~live[i]] = 0.0
        q = np.abs(dw)
        cost[i] = cost_mult * (q @ costs.cost_rate(q * nav * aum, ADV[i], VOL[i]))
        turn[i] = q.sum() / 2
        w = w + dw
        W[i] = w
        nav *= 1 + price[i] - fund[i] - cost[i]
    s = lambda a: pd.Series(a, index=idx)
    return Result(s(price), s(fund), s(cost), s(price - fund - cost), s(turn),
                  pd.DataFrame(W, index=idx, columns=close.columns))
